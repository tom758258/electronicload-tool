"""Input Timer validation, deadlines and cleanup contracts."""
import json
from pathlib import Path
import re
import sys

import pytest

from ._support import RESOURCE, _script_runner, assert_validation_average_plan


@pytest.mark.parametrize('mode_args,planned,windows_powershell', [
    (['-Mode', 'input-timer'], True, True),
    (['-InputTimerOnly'], True, False),
    (['-InputTimerOnly'], False, False),
])
def test_input_timer_script_plan_and_live_refusal(run_script, mode_args, planned, windows_powershell):
    # Keep the legacy shortcut and exercise the real abbreviated entry on Windows PowerShell 5.1.
    result = run_script([*mode_args, *(['-PlanOnly'] if planned else [])],
                        windows_powershell=windows_powershell)
    assert result.returncode == (0 if planned else 2), result.stdout + result.stderr
    if not planned:
        assert 'requires an interactive console' in result.stdout
    paths = re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)
    assert paths
    text = Path(paths[-1]).read_text(encoding='utf-8-sig')
    report = json.loads(text)
    assert report['overall_status'] == ('PLAN ONLY' if planned else 'BLOCKED')
    assert report['prechecks']['plan'] == 'PASS'
    assert report['prechecks']['preflight'] == 'NOT RUN'
    assert report['modes'] == ['input-timer']
    assert report['hardware_touched'] is False
    assert report['summary_counts']['passed'] == report['summary_counts']['failed'] == 0
    assert all(c['status'] == 'NOT RUN' for c in report['cases'])
    assert RESOURCE not in text
    assert not (Path(paths[-1]).parents[1] / 'private').exists()
    commands = [c['command'] for c in report['cases']]
    assert commands.count('input-on') == commands.count('input-off') == 1
    assert 'set-input-timer' in commands and commands.count('input-timer-status') == 3
    assert 'transient-enable' not in commands and 'set-cv' not in commands
    on = next(c for c in report['cases'] if c['command'] == 'input-on')
    assert '--confirm' in on['arguments'] and 'input-timer' in on['arguments']
    assert report['declared_source_limits']['current_a'] == 0.8
    assert report['declared_source_limits']['voltage_v'] == 5
    cases = {case['name']: case for case in report['cases']}
    assert_validation_average_plan(cases, True)
    args = cases['timer-setup']['arguments']
    assert args[args.index('--seconds') + 1] == '5'
    assert '10 s cutoff' in cases['timer-on']['condition']
    assert 'SCPI ON write start' in cases['timer-expiry']['condition']


@pytest.mark.parametrize('extra', [['-Modes', 'cc'], ['-TimerSeconds', '0'],
                                   ['-TimerSeconds', '11'], ['-TimerSeconds', '1.5'],
                                   ['-Current', '0.9'], ['-Current', '3']])
def test_input_timer_script_invalid_settings_and_selection(run_script, extra):
    result = run_script(['-InputTimerOnly', *extra])
    assert result.returncode != 0, result.stdout + result.stderr
    if extra == ['-Current', '0.9']:
        assert 'CC current must not exceed the declared source current limit.' in result.stdout
        assert 'Report:' not in result.stdout


def test_input_timer_is_also_selectable_with_modes(run_script):
    result = run_script(['-PlanOnly', '-Modes', 'input-timer', '-TimerSeconds', '3'])
    assert result.returncode == 0, result.stdout + result.stderr
    report_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
    report = json.loads(report_path.read_text(encoding='utf-8-sig'))
    names = [case['name'] for case in report['cases']]
    assert 'timer-on' in names and 'timer-disable' in names
    assert 'trigger-snapshot' not in names and 'set-cc-high' not in names
    assert report['overall_status'] == 'PLAN ONLY' and report['prechecks']['plan'] == 'PASS'
    assert report['hardware_touched'] is False
    assert all(case['status'] == 'NOT RUN' for case in report['cases'])
    cases = {case['name']: case for case in report['cases']}
    assert '10 s cutoff' in cases['timer-on']['condition']
    assert 'SCPI ON write start' in cases['timer-expiry']['condition']
    args = cases['timer-setup']['arguments']
    assert args[args.index('--seconds') + 1] == '3'

    refused = run_script(['-Modes', 'input-timer', '-TimerSeconds', '3'])
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert 'cutoff applies only to the 5 s Timer trial' in refused.stdout
    refused_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', refused.stdout)[-1])
    refused_report = json.loads(refused_path.read_text(encoding='utf-8-sig'))
    assert refused_report['overall_status'] == 'BLOCKED'
    assert refused_report['prechecks']['plan'] == 'PASS'
    assert refused_report['modes'] == ['input-timer']
    assert refused_report['hardware_touched'] is False
    assert all(case['status'] == 'NOT RUN' for case in refused_report['cases'])


TIMER_EXPIRY_CASES = [
    ('normal-expiry-query-delay', 1, 'PASS', None),
    ('early-expiry-within-resolution', 1, 'PASS', None),
    ('late-on-observation', 1, 'PASS', None),
    ('crossing-off', 1, 'FAIL', 'timer_automatic_off_unconfirmed'),
    ('unbracketed-off', 1, 'FAIL', 'timer_automatic_off_unconfirmed'),
    ('stays-on', 1, 'FAIL', 'timer_expiry_unconfirmed'),
    ('invalid', 1, 'FAIL', 'readback_mismatch'),
    ('late-off', 1, 'FAIL', 'timer_expiry_unconfirmed'),
    ('late-on-confirmation', 0, 'FAIL', 'timer_expiry_unconfirmed'),
    ('early-off', 1, 'FAIL', 'timer_expiry_early'),
    ('unconfirmed-timing', 1, 'FAIL', 'timer_timing_unconfirmed'),
]


@pytest.fixture(scope="module")
def timer_expiry_batch(tmp_path_factory):
    cases = [scenario for scenario, _, _, _ in TIMER_EXPIRY_CASES]
    results = _script_runner(tmp_path_factory.mktemp("timer_expiry_batch"))(
        [], batch=cases, harness="""
$script:watch = @{ElapsedMilliseconds=1000}
$script:timerOnStartMs = 0
$script:timerOnConfirmedMs = 500
$script:timerOnTiming = @{on_write_started_ns=10000000000L;on_confirmed_ns=10500000000L}
$script:launches = 0
$script:perCommandDeadlineMs = 30000
$TimerSeconds = '5'
$script:report = @{results=@([ordered]@{name='timer-expiry';status='NOT RUN'})}
function Get-TimerMonotonicNs {
    if ($Scenario -eq 'late-on-confirmation') { return 16001000000L }
    return 11000000000L
}
function Assert-Runtime($Result, [string]$Name) {}
function Read-ValidationAnswer { throw 'Timer result must not ask the operator.' }
function New-Observation([long]$Start, [long]$End, [string]$State) {
    @{seconds=5;enabled=($State -eq 'ON');input_state=$State;
      timer_timing=@{query_started_ns=$Start;query_completed_ns=$End}}
}
function Invoke-LiveCommand([string]$Command, [string]$CaseName, [string[]]$ExtraArgs,
                            [int]$DeadlineMs, [long]$TimerObservationDeadlineNs) {
    $script:launches++
    if ($Command -cne 'input-timer-status' -or $TimerObservationDeadlineNs -ne 16000000000L) {
        throw 'Unexpected observation command or deadline.'
    }
    $settings = $ExtraArgs[-1] | ConvertFrom-Json
    if ($settings.seconds -ne 5 -or $settings.on_write_started_ns -ne 10000000000L -or
        $settings.on_confirmed_ns -ne 10500000000L) { throw 'Missing SCPI timing context.' }
    # Both physical events in the approved resolution give identical evidence.
    $on = New-Observation 14450000000L 14600000000L 'ON'
    $off = New-Observation 15200000000L 15350000000L 'OFF'
    switch ($Scenario) {
        'late-on-observation' { $on = New-Observation 15010000000L 15160000000L 'ON' }
        'crossing-off' { $on = New-Observation 13900000000L 14050000000L 'ON' }
        'unbracketed-off' { $on = $null }
        'stays-on' { $off = New-Observation 15200000000L 15350000000L 'ON' }
        'invalid' { $on.input_state = 'UNKNOWN' }
        'late-off' { $off = New-Observation 15900000000L 16050000000L 'OFF' }
        'early-off' { $off = New-Observation 14700000000L 14850000000L 'OFF' }
        'unconfirmed-timing' { $on.timer_timing = $null }
    }
    $script:report.results[0]['observed_at_ns'] = $off.timer_timing.query_completed_ns
    $script:report.results[0]['observed_at_ms'] = 5500
    @{result=@{timer_observations=@($on,$off | Where-Object { $null -ne $_ })}}
}
try {
    Invoke-TimerExpiry @{name='timer-expiry';command='input-timer-status';args=@()}
    if ($script:report.results[0].status -ne 'NOT RUN') { throw 'Expiry was marked before cleanup.' }
    Confirm-TimerExpiry
}
catch { if ($script:report.results[0].status -ne 'FAIL') { throw } }
$entry = $script:report.results[0]
@{launches=$script:launches;status=$entry.status;error_code=$entry.error_code;
  bracket=$entry.timer_expiry_bracket} | ConvertTo-Json -Depth 4 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario,launches,status,code', TIMER_EXPIRY_CASES)
@pytest.mark.validation_safety
def test_timer_expiry_requires_automatic_off_within_scpi_window(timer_expiry_batch, scenario, launches, status, code):
    result = timer_expiry_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    bracket = evidence.pop('bracket')
    assert evidence == {'launches': launches, 'status': status, 'error_code': code}
    if status == 'PASS':
        assert 0 <= bracket['uncertainty_ns'] <= bracket['resolution_ns'] == 10**9
        assert bracket['first_off_completed_ns'] >= bracket['expected_expiry_ns']
        assert bracket['uncertainty_ns'] == bracket['first_off_completed_ns'] - bracket['last_on_started_ns']

@pytest.mark.parametrize('scenario,code', [
    ('late-readback', 'timer_expiry_unconfirmed'),
    ('command-timeout', 'deadline_expired'),
    ('observation-timeout', 'timer_expiry_unconfirmed'),
])
@pytest.mark.validation_safety
def test_timer_expiry_preserves_cleanup_when_communication_is_trusted(run_script, tmp_path, scenario, code):
    fake_cli = tmp_path / 'fake_timer_cli.py'
    fake_cli.write_text(
        'import json\n'
        'import sys\n'
        'import time\n'
        'command = sys.argv[1]\n'
        'result = {"visa": {"library": "fake", "manufacturer": "fake"}, "input_state": "OFF"}\n'
        'if command == "input-timer-status":\n'
        '    if sys.argv[2] != "late-readback":\n'
        '        time.sleep(1.2)\n'
        '    result.update(seconds=5, enabled=True, input_state="ON")\n'
        'print(json.dumps({"ok": True, "result": result}))\n', encoding='utf-8')
    result = run_script(['-Scenario', scenario], extra_env={
        'FAKE_TIMER_PYTHON': sys.executable, 'FAKE_TIMER_CLI': str(fake_cli),
    }, harness="""
$script:calls = @()
$script:report = @{status='NOT RUN';results=@([ordered]@{name='timer-expiry';status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = if ($Scenario -eq 'command-timeout') { 600 } else { 900000 }
$script:expectedLibrary = 'fake'
$script:expectedManufacturer = 'fake'
$script:triggerSelected = $true
$script:triggerManaged = $true
$script:triggerTrusted = $true
$inputOnAttempted = $true
$timerEnableAttempted = $true
$TimerSeconds = '5'
$script:timerOnStartMs = -1000
$script:timerOnConfirmedMs = -750
$script:timerOnTiming = @{on_write_started_ns=1000000000L;on_confirmed_ns=1100000000L}
$script:clockReads = 0
function Get-TimerMonotonicNs {
    $script:clockReads++
    if ($Scenario -eq 'late-readback' -and $script:clockReads -ge 5) { return 7001000000L }
    if ($Scenario -eq 'observation-timeout') { return 6600000000L }
    return 5500000000L
}
function New-CliProcessInfo([string[]]$Arguments) {
    $command = $Arguments[2]
    $script:calls += $command
    $start = [Diagnostics.ProcessStartInfo]::new($env:FAKE_TIMER_PYTHON)
    $start.Arguments = '\"{0}\" {1} {2}' -f $env:FAKE_TIMER_CLI, $command, $Scenario
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    return $start
}
# Run the outer script's cleanup with the flags left by a dispatched Timer trial.
$main = $ast.EndBlock.Statements | Where-Object { $null -ne $_.Finally } | Select-Object -Last 1
$cleanup = $main.Finally.Extent.Text
$script:watch = [Diagnostics.Stopwatch]::StartNew()
try { Invoke-TimerExpiry @{name='timer-expiry';command='input-timer-status';args=@()} }
catch {
    if ($script:report.results[0].status -ne 'FAIL') { throw }
    $script:report.status = 'FAIL'
} finally {
    . ([scriptblock]::Create($cleanup.Substring(1, $cleanup.Length - 2)))
}
@{calls=$script:calls;error_code=$script:report.results[0].error_code;
  statuses=@($script:report.results | ForEach-Object { $_.status })} | ConvertTo-Json -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence['error_code'] == code and evidence['statuses'][0] == 'FAIL'
    if scenario == 'late-readback':
        assert evidence['calls'] == ['input-timer-status', 'input-off', 'input-state', 'input-timer-disable']
        assert evidence['statuses'][1:] == ['PASS'] * 3
    else:
        assert evidence['calls'] == ['input-timer-status']
        assert evidence['statuses'][1:] == ['NOT RUN'] * 3
        assert 'independent operator action required' in result.stdout


@pytest.mark.parametrize('scenario', ['timely', 'late-on', 'late-on-with-trigger'])
@pytest.mark.validation_safety
def test_input_timer_on_subprocess_respects_scpi_deadline(run_script, tmp_path, scenario):
    write_stamp = tmp_path / 'on-write-ns'
    with (tmp_path / 'sitecustomize.py').open('a', encoding='utf-8') as preload:
        preload.write("""
import os
import sys
from contextlib import contextmanager
from time import monotonic_ns, sleep

sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_hardware_validation import ValidationFake
from electronicload_tool_core import control, readonly

class TimerFake(ValidationFake):
    def write(self, command):
        if command == 'INP ON':
            Path(os.environ['FAKE_TIMER_WRITE_STAMP']).write_text(str(monotonic_ns()))
        super().write(command)

    def query(self, command):
        if self.input and command == 'INP:STAT?' and os.environ['FAKE_TIMER_SCENARIO'] != 'timely':
            sleep(12)
        return super().query(command)

@contextmanager
def fake_session(_resource, *, query_delay_s):
    fake = TimerFake()
    fake.current = 1
    fake.values.update({'INP:TIM:DEL': '5', 'INP:TIM': '1'})
    if 'input-on' in sys.argv:
        sleep(0.8)
    yield fake, {'library': 'fake', 'manufacturer': 'fake'}

control.open_session = readonly.open_session = fake_session
""")
    result = run_script(['-Scenario', scenario], extra_env={
        'FAKE_TIMER_PYTHON': sys.executable, 'FAKE_TIMER_RESOURCE': RESOURCE,
        'FAKE_TIMER_WRITE_STAMP': str(write_stamp), 'FAKE_TIMER_SCENARIO': scenario,
    }, harness="""
$python = $env:FAKE_TIMER_PYTHON
$repo = (Get-Location).Path
$script:connectionArgs = @('--resource', $env:FAKE_TIMER_RESOURCE)
$script:report = @{status='NOT RUN';results=@([ordered]@{name='timer-on';status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = 900000
$script:expectedLibrary = 'fake'
$script:expectedManufacturer = 'fake'
$script:triggerSelected = $Scenario -eq 'late-on-with-trigger'
$script:triggerManaged = $script:triggerSelected
$script:triggerTrusted = $true
$script:timerPowered = $true
$inputOnAttempted = $true
$timerEnableAttempted = $true
$TimerSeconds = '5'
$main = $ast.EndBlock.Statements | Where-Object { $null -ne $_.Finally } | Select-Object -Last 1
$cleanup = $main.Finally.Extent.Text
$watch = [Diagnostics.Stopwatch]::StartNew()
$realProcessInfo = ${function:New-CliProcessInfo}
function New-CliProcessInfo([string[]]$Arguments) {
    if ($Arguments[2] -ceq 'input-off') { $script:cleanupDispatchedNs = Get-TimerMonotonicNs }
    & $realProcessInfo $Arguments
}
try {
    $on = Invoke-LiveCommand -Command 'input-on' -CaseName 'timer-on' -ExtraArgs @(
        '--hardware-validation', 'input-timer', '--confirm', '--validation-settings-json',
        '{"seconds":5,"range":"high","current":1}')
} catch {
    $failureNs = Get-TimerMonotonicNs
    if ($script:report.results[0].status -ne 'FAIL') { throw }
    $script:report.status = 'FAIL'
} finally {
    . ([scriptblock]::Create($cleanup.Substring(1, $cleanup.Length - 2)))
}
@{failure_ns=$failureNs;cleanup_dispatched_ns=$script:cleanupDispatchedNs;
  timing=$on.result.timer_timing;error_code=$script:report.results[0].error_code;
  statuses=@($script:report.results | ForEach-Object { $_.status })} | ConvertTo-Json -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert write_stamp.exists(), result.stdout + result.stderr
    write_ns = int(write_stamp.read_text())
    if scenario == 'timely':
        assert evidence['statuses'] == ['PASS'] * 4
        assert evidence['timing']['on_write_started_ns'] <= write_ns <= evidence['timing']['on_confirmed_ns']
    else:
        assert evidence['error_code'] == 'timer_expiry_unconfirmed'
        if scenario == 'late-on-with-trigger':
            assert evidence['statuses'] == ['FAIL', 'NOT RUN', 'NOT RUN', 'NOT RUN']
            assert evidence['cleanup_dispatched_ns'] is None
            assert 'independent operator action required' in result.stdout
            handled_ns = evidence['failure_ns']
        else:
            assert evidence['statuses'] == ['FAIL', 'PASS', 'PASS', 'PASS']
            handled_ns = evidence['cleanup_dispatched_ns']
        # Allow process scheduling overhead while distinguishing a launch-relative timeout
        # and the late reply from the approved six seconds after the write starts.
        assert 5.75 <= (handled_ns - write_ns) / 1e9 <= 7.5


@pytest.mark.parametrize('scenario,command,deadline,code', [
    ('Timer', 'input-on', 7_000_000_000, 'timer_expiry_unconfirmed'),
    ('Workflow', 'cc-timed-load', 11_000_000_000, 'workflow_cleanup_unconfirmed'),
])
@pytest.mark.validation_safety
def test_powered_deadline_notifies_operator_before_waiting_for_stuck_process(run_script, scenario, command, deadline,
                                                                           code):
    result = run_script(['-Scenario', scenario], harness="""
$script:nowNs = 1000000000L
$case = if ($Scenario -ceq 'Timer') { 'timer-on' } else { 'workflow-cc-timed-load' }
$command = if ($Scenario -ceq 'Timer') { 'input-on' } else { 'cc-timed-load' }
$script:report = @{status='NOT RUN';results=@([ordered]@{name=$case;status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = 900000
$script:watch = [Diagnostics.Stopwatch]::StartNew()
$script:timerPowered = $Scenario -ceq 'Timer'
$inputOnAttempted = $script:timerPowered
$timerEnableAttempted = $script:timerPowered
$TimerSeconds = '5'
$script:calls = @()
function Get-TimerMonotonicNs { $script:nowNs }
function New-LiveCliProcess([string[]]$Arguments) {
    $script:calls += $Arguments[2]
    $signal = [Text.Encoding]::UTF8.GetBytes("$Scenario INP ON write started: 1000000000`n")
    $process = [pscustomobject]@{
        HasExited = $false
        StandardOutput = [IO.StreamReader]::new([IO.MemoryStream]::new())
        StandardError = [IO.StreamReader]::new([IO.MemoryStream]::new($signal))
    }
    $process | Add-Member ScriptMethod Start { $true }
    $process | Add-Member ScriptMethod Kill { $script:killNs = Get-TimerMonotonicNs }
    $process | Add-Member ScriptMethod WaitForExit {
        param([int]$Milliseconds)
        $script:nowNs += [long]$Milliseconds * 1000000L
        $false
    }
    $process | Add-Member ScriptMethod Dispose {
        $this.StandardOutput.Dispose()
        $this.StandardError.Dispose()
    }
    return $process
}
function Write-Host([string]$Message) {
    if ($Message -like '*independent*' -and -not $script:notice) {
        $script:notice = @{at_ns=(Get-TimerMonotonicNs);status=$script:report.status;
                           error_code=$script:report.results[0].error_code}
    }
    Microsoft.PowerShell.Utility\\Write-Host $Message
}
$main = $ast.EndBlock.Statements | Where-Object { $null -ne $_.Finally } | Select-Object -Last 1
$cleanup = $main.Finally.Extent.Text
try { Invoke-LiveCommand -Command $command -CaseName $case }
catch {
    if (-not $script:report.results[0].error_code) { throw }
    $script:report.status = 'FAIL'
} finally {
    . ([scriptblock]::Create($cleanup.Substring(1, $cleanup.Length - 2)))
}
@{notice=$script:notice;kill_ns=$script:killNs;completed_ns=(Get-TimerMonotonicNs);
  calls=@($script:calls);statuses=@($script:report.results | ForEach-Object { $_.status })} |
    ConvertTo-Json -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence['notice'] == {
        'at_ns': deadline, 'status': 'FAIL', 'error_code': code,
    }
    assert evidence['kill_ns'] == deadline
    assert evidence['completed_ns'] == deadline + 5_000_000_000
    assert evidence['calls'] == [command]
    assert evidence['statuses'] == ['FAIL'] + (['NOT RUN'] * 3 if scenario == 'Timer' else [])


@pytest.mark.validation_safety
def test_timer_expiry_script_observes_with_one_real_cli_process(run_script, tmp_path):
    # Exercise the actual process/CLI/session boundary that caused the
    # former polling interval to exceed the approved one-second bracket.
    with (tmp_path / 'sitecustomize.py').open('a', encoding='utf-8') as preload:
        preload.write("""
import os
import sys
from contextlib import contextmanager
from time import monotonic_ns, sleep

sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_hardware_validation import ValidationFake
from electronicload_tool_core import control

@contextmanager
def fake_session(_resource, *, query_delay_s):
    class TimerObserver(ValidationFake):
        def query(self, command):
            if command == 'INP:STAT?':
                self.input = monotonic_ns() < int(os.environ['FAKE_TIMER_ON_NS']) + 5_010_000_000
            response = super().query(command)
            sleep(0.15)
            return response

        def write(self, command):
            raise AssertionError('Timer observation must be read-only')

    with Path(os.environ['FAKE_TIMER_SESSIONS']).open('a') as log:
        log.write('session\\n')
    fake = TimerObserver()
    fake.query_delay = 0.15
    fake.values.update({'INP:TIM:DEL': '5', 'INP:TIM': '1'})
    yield fake, {'library': 'fake', 'manufacturer': 'fake'}

control.open_session = fake_session
""")
    sessions = tmp_path / 'sessions.txt'
    result = run_script([], extra_env={'FAKE_TIMER_PYTHON': sys.executable,
                                      'FAKE_TIMER_RESOURCE': RESOURCE,
                                      'FAKE_TIMER_SESSIONS': str(sessions)}, harness="""
$python = $env:FAKE_TIMER_PYTHON
$repo = (Get-Location).Path
$script:connectionArgs = @('--resource', $env:FAKE_TIMER_RESOURCE)
$script:report = @{status='NOT RUN';results=@([ordered]@{name='timer-expiry';status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = 900000
$script:expectedLibrary = 'fake'
$script:expectedManufacturer = 'fake'
$watch = [Diagnostics.Stopwatch]::StartNew()
$script:timerPowered = $true
$TimerSeconds = '5'
$now = Get-TimerMonotonicNs
$script:timerOnTiming = @{on_write_started_ns=($now - 1000000000L);on_confirmed_ns=$now}
$script:timerOnStartMs = -1000
$script:timerOnConfirmedMs = 0
$env:FAKE_TIMER_ON_NS = [string]$script:timerOnTiming.on_write_started_ns
function Read-ValidationAnswer { throw 'Timer result must not ask the operator.' }
Invoke-TimerExpiry @{name='timer-expiry';command='input-timer-status';args=@()}
$entry = $script:report.results[0]
@{status=$entry.status;bracket=$entry.timer_expiry_bracket} | ConvertTo-Json -Depth 4 -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence['status'] == 'NOT RUN'  # Real cleanup remains a separate requirement.
    assert 0 <= evidence['bracket']['uncertainty_ns'] <= 10**9
    assert evidence['bracket']['first_off_completed_ns'] >= evidence['bracket']['expected_expiry_ns']
    assert sessions.read_text().splitlines() == ['session']
