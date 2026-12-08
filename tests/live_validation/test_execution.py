"""Validation execution, Workflow evidence, and reporting contracts."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from ._support import (
    FULL_MODES, RESOURCE, ROOT, _script_runner, assert_validation_average_plan,
)


def test_workflow_csv_evidence_requires_valid_samples(run_script, tmp_path):
    # One function-only host per PowerShell engine, independent files/reports.
    # No CLI process, instrument dispatch or shared outcome between cases.
    cases = []
    fields = ['sample_index', 'elapsed_s', 'voltage_v', 'current_a', 'power_w']
    for scenario, discharge, missing, early in (
        ('timed-full', False, (), False),
        ('timed-missing', False, ('power_w',), False),
        ('discharge-partial', True, ('power_w',), False),
        ('discharge-missing-voltage', True, ('voltage_v',), False),
        ('discharge-missing-current', True, ('current_a',), False),
        ('discharge-missing-both', True, ('voltage_v', 'current_a'), False),
        ('discharge-early-missing-power', True, ('power_w',), True),
        ('timed-precision', False, (), False),
        ('discharge-precision', True, (), False),
        ('discharge-value-mismatch', True, (), False),
        ('discharge-nonfinite', True, (), False),
        ('timed-invalid-number', False, (), False),
        ('timed-empty-number', False, (), False),
        ('automatic-log', False, (), False),
        ('automatic-until', False, (), False),
        ('automatic-until-mismatch', False, (), False),
        ('maintain-log', False, (), False),
        ('maintain-until', False, (), False),
        ('maintain-until-mismatch', False, (), False),
    ):
        columns = fields + (['capacity_ah'] if discharge else [])
        row = dict(sample_index=1, elapsed_s=0.5, voltage_v=5, current_a=0.1, power_w=0.5)
        if scenario.startswith(('automatic-until', 'maintain-until')):
            columns = ['sample_index', 'elapsed_s', 'current_a']
            row.pop('voltage_v')
            row.pop('power_w')
        samples = [row]
        if discharge:
            row['capacity_ah'] = 0
            samples.append(dict(row, sample_index=2, elapsed_s=4, capacity_ah=0.0001))
            samples[-1].pop('power_w')  # The legal capacity-cutoff tail.
        for field in missing:
            samples[0 if early else -1].pop(field, None)
        # Synthetic long decimal and exponent values, not private instrument data.
        if scenario.endswith('-precision'):
            row['elapsed_s'] = 0.5123456789012345
            if discharge:
                row['capacity_ah'] = 1.2345678901234567e-5
                samples[-1]['capacity_ah'] = 0.00012345678901234567
        csv_samples = [sample.copy() for sample in samples]
        if scenario == 'discharge-value-mismatch':
            csv_samples[-1]['capacity_ah'] = 0.000100000000000001
        elif scenario == 'discharge-nonfinite':
            csv_samples[-1]['capacity_ah'] = 'NaN'
        elif scenario in ('automatic-until-mismatch', 'maintain-until-mismatch'):
            csv_samples[0]['current_a'] = 0
        elif scenario == 'timed-invalid-number':
            csv_samples[0]['elapsed_s'] = '0.5x'
        elif scenario == 'timed-empty-number':
            csv_samples[0]['elapsed_s'] = ''
        path = tmp_path / (scenario + '.csv')
        path.write_text(','.join(columns) + '\n' + '\n'.join(
            ','.join(str(sample.get(field, '')) for field in columns) for sample in csv_samples
        ) + '\n', encoding='utf-8')
        cases.append({'scenario': scenario, 'discharge': discharge, 'path': str(path), 'samples': samples})

    harness = """
$outcomes = @(foreach ($trial in (ConvertFrom-Json $env:WORKFLOW_CASES)) {
    $name = switch -Wildcard ($trial.scenario) {
        'discharge-*' { 'workflow-cc-discharge' }
        'automatic-log' { 'workflow-measure-log-automatic' }
        'automatic-until*' { 'workflow-measure-until-automatic' }
        'maintain-log' { 'workflow-measure-log-maintain-on' }
        'maintain-until*' { 'workflow-measure-until-maintain-on' }
        default { 'workflow-cc-timed-load' }
    }
    $entry = [ordered]@{name=$name;status='NOT RUN';arguments=@('--csv',$trial.path);
        response=@{result=@{input_control='automatic';input_state='OFF';cleanup=@{off_confirmed=$true};sample_count=@($trial.samples).Count;
            samples=@($trial.samples);csv_written=$true;load_duration_confirmed=$true;
            load_evidence_source='instrument_current_samples';load_evidence_tail_ns=0L;
            load_evidence_resolution_ns=1000000000L;current_samples=@(1,2);
            stop_reason='capacity_cutoff';capacity_ah=0.0001}}}
    if ($trial.scenario -clike 'maintain-*') {
        $entry.response.result.input_control = 'maintain'
        $entry.response.result.maintain_evidence = @{initial_input_state='ON';final_input_state='ON'}
    }
    $script:report = @{results=@($entry)}
    $message = $null
    try { Confirm-WorkflowLoad $name } catch {
        if ($entry.error_code -cne 'workflow_csv_mismatch') { throw }
        $message = $_.Exception.Message
    }
    @{scenario=$trial.scenario;status=$entry.status;code=$entry.error_code;csv_complete=$entry.workflow_csv_complete;
        message=$message}
})
ConvertTo-Json -InputObject $outcomes -Compress
"""
    accepted_cases = {'timed-full', 'discharge-partial', 'timed-precision', 'discharge-precision',
                      'automatic-log', 'automatic-until', 'maintain-log', 'maintain-until'}
    locations = {'timed-missing': 'row 1, field power_w',
                 'discharge-missing-voltage': 'row 2, field voltage_v',
                 'discharge-missing-current': 'row 2, field current_a',
                 'discharge-missing-both': 'row 2, field voltage_v',
                 'discharge-early-missing-power': 'row 1, field power_w',
                 'discharge-value-mismatch': 'row 2, field capacity_ah',
                 'discharge-nonfinite': 'row 2, field capacity_ah',
                 'timed-invalid-number': 'row 1, field elapsed_s',
                 'timed-empty-number': 'row 1, field elapsed_s',
                 'automatic-until-mismatch': 'row 1, field current_a',
                 'maintain-until-mismatch': 'row 1, field current_a'}
    # The two numeric parsing engines must each exercise the same acceptance
    # and rejection cases. On non-Windows only the available engine is used.
    for windows_powershell in ((False, True) if os.name == 'nt' else (False,)):
        result = run_script([], extra_env={'WORKFLOW_CASES': json.dumps(cases)},
                            harness=harness, windows_powershell=windows_powershell)
        assert result.returncode == 0, result.stdout + result.stderr
        evidence = json.loads(result.stdout.splitlines()[-1])
        assert len(evidence) == len(cases)
        for outcome, case in zip(evidence, cases):
            scenario = case['scenario']
            accepted = scenario in accepted_cases
            message = outcome.pop('message')
            assert outcome == {
                'scenario': scenario, 'status': 'PASS' if accepted else 'FAIL',
                'code': None if accepted else 'workflow_csv_mismatch',
                'csv_complete': True if accepted else None,
            }
            assert (message is None) if accepted else (locations[scenario] in message)


@pytest.mark.validation_safety
def test_workflow_validation_recomputes_condition_from_samples(run_script):
    scenarios = {"accepted": None, "sliding": None, "incorrect_retention": "workflow_samples_mismatch"}
    scenarios.update(dict.fromkeys(("below_ratio", "short_window", "invalid_sample", "invalid_earlier_sample",
                                    "incorrect_summary", "late_stop", "late_stop_single"),
                                   "workflow_condition_unconfirmed"))
    outcomes = run_script([], batch=list(scenarios), harness="""
$name = 'workflow-measure-until'
$entry = [ordered]@{name=$name;status='PASS'}
$script:report = [ordered]@{results=@($entry)}
$values = switch ($Scenario) {
    'below_ratio' { @(5, 4, 4) }
    'short_window' { @(5, 5) }
    'invalid_sample' { @(5, 5, '4') }
    'invalid_earlier_sample' { @('4', 4, 5, 5) }
    'sliding' { @(4, 4, 5, 5) }
    'late_stop' { @(5, 5, 4, 5) }
    'late_stop_single' { @(5, 5) }
    default { @(5, 5, 4) }
}
$index = 0
$rows = @($values | ForEach-Object { $index++; [pscustomobject]@{sample_index=$index;voltage_v=$_} })
$result = @{
    samples=$rows; sample_count=$rows.Count; retained_sample_count=$rows.Count; samples_truncated=$false;
    stop_reason='condition_met'; condition_evaluation=@{
        window_size=3; window_sample_count=3; matched_sample_count=2; required_match_count=2;
        match_ratio=66; observed_match_ratio=(200/3)
    }
}
if ($Scenario -eq 'incorrect_retention') { $result.retained_sample_count = 1 }
if ($Scenario -eq 'incorrect_summary') { $result.condition_evaluation.matched_sample_count = 3 }
$arguments = @('--metric','voltage','--operator','ge','--threshold','5','--timeout-s','2')
if ($Scenario -eq 'late_stop_single') {
    $result.condition_evaluation = @{
        window_size=1; window_sample_count=1; matched_sample_count=1; required_match_count=1;
        match_ratio=100; observed_match_ratio=100
    }
} else { $arguments += @('--window-size','3','--match-ratio','66') }
try {
    Confirm-WorkflowMeasurement $name $result $arguments
} catch {
    if (-not $entry.error_code) { throw }
}
$result = @{status=$entry.status;code=$entry.error_code}
ConvertTo-Json -InputObject $result -Compress
""")
    for outcome, code in zip(outcomes, scenarios.values(), strict=True):
        assert outcome.returncode == 0, outcome.stdout + outcome.stderr
        assert json.loads(outcome.stdout.splitlines()[-1]) == {
            "status": "PASS" if code is None else "FAIL", "code": code,
        }


def test_workflow_csv_finalizer_preserves_reporting(run_script, tmp_path):
    # Reuse the parsed real finally block, with independent files and report state.
    scenarios = ('minimal', 'debug', 'debug-failure')
    filenames = ('workflow-timed.csv', 'workflow-discharge.csv',
                 'workflow-automatic-log.csv', 'workflow-automatic-until.csv',
                 'workflow-maintain-log.csv', 'workflow-maintain-until.csv')
    for scenario in scenarios:
        root = tmp_path / scenario
        root.mkdir()
        for name in filenames:
            (root / name).write_text('sample_index,current_a\n1,0.1\n', encoding='utf-8')
        report_dir = root / 'report'
        report_dir.mkdir()
        if scenario == 'debug-failure':
            (report_dir / 'private').write_text('not a directory', encoding='utf-8')
    result = run_script([], extra_env={'WORKFLOW_ROOT': str(tmp_path)}, harness="""
function Save-Report { $script:reportsSaved++ }
function Show-Summary {}
$main = $ast.EndBlock.Statements | Where-Object { $null -ne $_.Finally } | Select-Object -Last 1
$cleanup = $main.Finally.Extent.Text
$finalizer = [scriptblock]::Create($cleanup.Substring(1, $cleanup.Length - 2))
$outcomes = @(foreach ($trial in @('minimal','debug','debug-failure')) {
    & {
        $root = Join-Path $env:WORKFLOW_ROOT $trial
        $script:report = @{status='PASS';results=@()}
        $script:reportDirectory = Join-Path $root 'report'
        $workflowTimedCsvPath = Join-Path $root 'workflow-timed.csv'
        $workflowDischargeCsvPath = Join-Path $root 'workflow-discharge.csv'
        $workflowAutomaticLogCsvPath = Join-Path $root 'workflow-automatic-log.csv'
        $workflowAutomaticUntilCsvPath = Join-Path $root 'workflow-automatic-until.csv'
        $workflowMaintainLogCsvPath = Join-Path $root 'workflow-maintain-log.csv'
        $workflowMaintainUntilCsvPath = Join-Path $root 'workflow-maintain-until.csv'
        $DebugArtifacts = $trial -ne 'minimal'
        $script:reportsSaved = 0
        . $finalizer
        @{scenario=$trial;status=$script:report.status;reports_saved=$script:reportsSaved}
    }
})
ConvertTo-Json -InputObject $outcomes -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence == [
        {'scenario': scenario, 'status': 'FAIL' if scenario == 'debug-failure' else 'PASS',
         'reports_saved': 1}
        for scenario in scenarios
    ]
    for scenario in scenarios:
        root = tmp_path / scenario
        for name in filenames:
            path = root / name
            if scenario == 'debug-failure':
                assert path.is_file()
            else:
                assert not path.exists()
                saved = root / 'report' / 'private' / name
                if scenario == 'debug':
                    assert saved.read_text(encoding='utf-8') == 'sample_index,current_a\n1,0.1\n'
                else:
                    assert not saved.exists()
    warnings = [line for line in result.stdout.splitlines() if 'Workflow CSV artifact cleanup failed' in line]
    assert len(warnings) == len(filenames) and all(str(tmp_path) not in line for line in warnings)


@pytest.mark.parametrize('scenario', ['timed', 'early-drop', 'voltage', 'late-off-reply', 'discharge-drop'])
@pytest.mark.validation_safety
def test_contributor_workflow_script_accepts_bounded_duration_evidence_after_confirmed_off(run_script, tmp_path, scenario):
    with (tmp_path / 'sitecustomize.py').open('a', encoding='utf-8') as preload:
        preload.write("""
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_hardware_validation import ValidationFake
from electronicload_tool_core import workflows
from time import sleep

@contextmanager
def fake_session(_resource, *, query_delay_s):
    class DelayedLoad(ValidationFake):
        def write(self, command):
            super().write(command)
            if command == 'INP OFF':
                self.off_written = True

        def query(self, command):
            response = super().query(command)
            if (command == 'INP:STAT?' and getattr(self, 'off_written', False)
                    and os.environ.get('FAKE_WORKFLOW_SCENARIO') == 'late-off-reply'):
                sleep(2.2)
                return response
            if self.input:
                sleep(self.query_delay)
                if command == 'MEAS:CURR?' and os.environ.get('FAKE_WORKFLOW_SCENARIO') in ('early-drop', 'discharge-drop'):
                    return '0'
                if command == 'MEAS:VOLT?' and os.environ.get('FAKE_WORKFLOW_SCENARIO') == 'voltage':
                    return '4.4'
            return response

    fake = DelayedLoad()
    fake.range = 6
    fake.query_delay = 0.15
    fake.values.update({'INP:TIM': '0', 'MEAS:CURR': '0.1', 'MEAS:VOLT': '5'})
    yield fake, {'library': 'fake', 'manufacturer': 'fake'}

workflows.open_session = fake_session
""")
    result = run_script([], extra_env={'FAKE_WORKFLOW_PYTHON': sys.executable, 'FAKE_WORKFLOW_RESOURCE': RESOURCE,
                                       'FAKE_WORKFLOW_SCENARIO': scenario,
                                       'FAKE_WORKFLOW_REPORT': str(tmp_path / 'workflow-report')}, harness="""
$python = $env:FAKE_WORKFLOW_PYTHON
$repo = (Get-Location).Path
$script:connectionArgs = @('--resource', $env:FAKE_WORKFLOW_RESOURCE)
$command = if ($env:FAKE_WORKFLOW_SCENARIO -cin @('voltage','discharge-drop')) { 'cc-discharge' } else { 'cc-timed-load' }
$caseName = "workflow-$command"
$script:reportDirectory = $env:FAKE_WORKFLOW_REPORT
$script:report = @{status='NOT RUN';prechecks=@{};artifact_mode='minimal';
    results=@([ordered]@{name=$caseName;command=$command;status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = 900000
$watch = [Diagnostics.Stopwatch]::StartNew()
$entry = $script:report.results[0]
function Read-ValidationAnswer { throw 'Workflow result must not ask the operator.' }
try {
    $extra = @('--hardware-validation', 'workflow', '--current', '0.1', '--range', 'low', '--confirm')
    if ($command -ceq 'cc-discharge') {
        $extra += @('--cutoff-voltage','4.5','--cutoff-capacity-ah','0.00010','--interval-s','0.5','--timeout-s','6')
    } else { $extra += @('--duration-s','5') }
    $null = Invoke-LiveCommand -Command $command -CaseName $caseName -ExtraArgs $extra
    Confirm-WorkflowLoad $caseName
} catch {
    if ($entry.error_code -cnotin @('workflow_load_unconfirmed','capacity_cutoff_unconfirmed','workflow_cleanup_unconfirmed')) { throw }
}
Save-Report
@{result=$entry.response.result;final_status=$entry.status;error_code=$entry.error_code;
  load_confirmed=$entry.load_duration_confirmed;diagnostics=$entry.error_diagnostics} | ConvertTo-Json -Depth 8 -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    public = (tmp_path / 'workflow-report/shareable/report.json').read_text(encoding='utf-8-sig')
    assert RESOURCE not in public
    case = json.loads(public)['cases'][0]
    if scenario == 'late-off-reply':
        assert case['status'] == 'FAIL' and case['error_code'] == 'workflow_cleanup_unconfirmed'
        assert case['manual_action_required']
        diagnostic = case['error_diagnostics']
        assert diagnostic['input_state'] == 'UNKNOWN' and not diagnostic['cleanup']['off_confirmed']
        assert diagnostic['off_reply_received_ns'] - diagnostic['off_write_started_ns'] > 2 * 10**9
        assert 'off_confirmed_ns' not in diagnostic
        return
    if scenario == 'voltage':
        assert evidence['final_status'] == 'FAIL' and evidence['error_code'] == 'capacity_cutoff_unconfirmed'
        diagnostic = case['error_diagnostics']
        assert diagnostic['stop_reason'] == 'voltage_cutoff'
        assert diagnostic['last_measurement']['voltage_v'] == 4.4
        assert diagnostic['elapsed_s'] >= 0 and diagnostic['cleanup']['off_confirmed']
        return
    if scenario == 'discharge-drop':
        assert case['status'] == 'FAIL' and case['error_code'] == 'workflow_load_unconfirmed'
        diagnostic = case['error_diagnostics']
        assert diagnostic['failed_measurement'] == {'voltage_v': 5, 'current_a': 0}
        assert diagnostic['sample_count'] == 0 and diagnostic['capacity_ah'] == 0
        assert diagnostic['cleanup']['off_confirmed']
        return
    if scenario == 'early-drop':
        assert evidence['final_status'] == 'FAIL' and evidence['error_code'] == 'workflow_load_unconfirmed'
        diagnostic = case['error_diagnostics']
        assert diagnostic['input_state'] == 'OFF' and diagnostic['cleanup']['off_confirmed']
        assert diagnostic['current_samples'][0]['current_a'] == 0
        assert diagnostic['off_confirmed_ns'] - diagnostic['on_write_started_ns'] <= 10**10
        return
    assert evidence['final_status'] == 'PASS'
    assert evidence['error_code'] is None
    workflow = evidence['result']
    assert workflow['stop_reason'] == 'duration_elapsed' and workflow['input_state'] == 'OFF'
    assert workflow['cleanup']['off_confirmed'] and workflow['load_duration_confirmed'] is True
    assert 5 <= (workflow['off_write_started_ns'] - workflow['on_write_started_ns']) / 1e9 <= 10
    assert (workflow['off_confirmed_ns'] - workflow['on_write_started_ns']) / 1e9 <= 10
    assert evidence['load_confirmed'] is True
    assert 0 <= workflow['load_evidence_tail_ns'] <= workflow['load_evidence_resolution_ns'] == 10**9
    assert workflow['load_evidence_source'] == 'instrument_current_samples'


@pytest.mark.validation_safety
def test_contributor_settings_displays_private_baseline_before_write_and_keeps_it_out_of_report(run_script, tmp_path):
    with (tmp_path / 'sitecustomize.py').open('a', encoding='utf-8') as preload:
        preload.write("""
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_hardware_validation import ValidationFake
from electronicload_tool_core import control
from test_trigger import TriggerFake

@contextmanager
def fake_session(_resource, *, query_delay_s):
    class SettingsFake(TriggerFake):
        def write(self, command):
            assert 'slew' not in sys.argv, 'Out-of-bounds baseline must be refused before writes.'
            assert (Path(os.environ['FAKE_SETTINGS_REPORT']) / 'baseline-visible').is_file()
            super().write(command)
            if ('list-cc' in sys.argv and sys.argv[sys.argv.index('--slot') + 1] == '1'
                    and command.startswith('LIST:WID 1,')):
                self.list_steps['LIST:SLEW? 2'] = '0.50001'

        def query(self, command):
            if command == 'VOLT:ON?' and self.values['VOLT:LATC'] == '0':
                raise TimeoutError()
            return super().query(command)

    fake = SettingsFake()
    fake.range = 6
    fake.values.update({'INP:TIM': '0', 'VOLT:ON': '0.536', 'VOLT:LATC': '1', 'CURR:SLEW:POS': '0.50001'})
    fake.list_steps = {f'LIST:{key}? {index}': value for index in (1, 2)
                       for key, value in (('LEV', '.2'), ('SLEW', '.1'), ('WID', '.3'))}
    if 'list-status' in sys.argv:
        fake.values['LIST:RANG'] = '61'
    if 'list' in sys.argv:
        fake.list_steps['LIST:WID? 1'] = '0.314159265358979'
        fake.ignore = 'LIST:WID 1,1'
    if 'trigger-observe' in sys.argv:
        fake.mode = 'LIST'
        fake.input = True
        fake.values['TRIG:SOUR'] = 'BUS'
        fake.values['LIST:RANG'] = '61'
    yield fake, {'library': 'fake', 'manufacturer': 'fake'}

control.open_session = fake_session
""")
    report_dir = tmp_path / 'report'
    report_dir.mkdir()
    result = run_script([], extra_env={'FAKE_SETTINGS_PYTHON': sys.executable, 'FAKE_SETTINGS_RESOURCE': RESOURCE,
                                       'FAKE_SETTINGS_REPORT': str(report_dir)}, harness="""
$python = $env:FAKE_SETTINGS_PYTHON
$repo = (Get-Location).Path
$script:reportDirectory = $env:FAKE_SETTINGS_REPORT
$script:connectionArgs = @('--resource', $env:FAKE_SETTINGS_RESOURCE)
$script:report = @{status='FAIL';prechecks=@{};artifact_mode='minimal';
    results=@([ordered]@{name='auxiliary-controls-von';command='contributor-settings';status='NOT RUN'})}
$script:perCommandDeadlineMs = 30000
$script:totalDeadlineMs = 900000
$watch = [Diagnostics.Stopwatch]::StartNew()
function Write-Host($Text) {
    if ($Text.StartsWith('Settings recovery baseline (private): ')) {
        New-Item -Path (Join-Path $script:reportDirectory 'baseline-visible') -ItemType File -Force | Out-Null
    }
    Microsoft.PowerShell.Utility\\Write-Host $Text
}
try {
    Invoke-LiveCommand -Command 'contributor-settings' -CaseName 'auxiliary-controls-von' -ExtraArgs @(
        '--trial', 'von', '--confirm-isolated')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='auxiliary-controls-slew';command='contributor-settings';status='NOT RUN'}
try {
    $null = Invoke-LiveCommand -Command 'contributor-settings' -CaseName 'auxiliary-controls-slew' -ExtraArgs @(
        '--trial', 'slew', '--confirm-isolated')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='trigger-bus-readback';command='list-status';status='NOT RUN'}
try {
    $null = Invoke-LiveCommand -Command 'list-status' -CaseName 'trigger-bus-readback' -ExtraArgs @('--hardware-validation','readback')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='list-cc-settings';command='contributor-settings';status='NOT RUN'}
try {
    $null = Invoke-LiveCommand -Command 'contributor-settings' -CaseName 'list-cc-settings' -DeadlineMs 300000 -ExtraArgs @(
        '--trial','list-cc','--slot','1','--confirm-isolated')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='list-cc-recall';command='contributor-settings';status='NOT RUN'}
try {
    $null = Invoke-LiveCommand -Command 'contributor-settings' -CaseName 'list-cc-recall' -DeadlineMs 300000 -ExtraArgs @(
        '--trial','list-cc','--slot','2','--confirm-isolated')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='trigger-bus-dispatch';command='trigger-observe';status='NOT RUN'}
$settings = '{"function":"LIST","trigger":{"source":"BUS"},"configuration":{"range":"low","repeat_count":1,"steps":[{"current_a":0.1,"slew_a_per_us":0.1,"width_s":2},{"current_a":0.2,"slew_a_per_us":0.1,"width_s":2}]}}'
try {
    $deadline = (Get-TimerMonotonicNs) + 14000000000L
    $null = Invoke-LiveCommand -Command 'trigger-observe' -CaseName 'trigger-bus-dispatch' -ExtraArgs @(
        '--hardware-validation','trigger','--validation-settings-json',$settings,'--observation-seconds','15',
        '--deadline-ns',[string]$deadline,'--confirm')
} catch { Write-Host $_.Exception.Message }
$script:report.results += [ordered]@{name='list-status';command='contributor-settings';status='NOT RUN'}
try {
    $null = Invoke-LiveCommand -Command 'contributor-settings' -CaseName 'list-status' -ExtraArgs @(
        '--trial','list','--confirm-isolated')
} catch { Write-Host $_.Exception.Message }
# Success responses also contain private untouched baseline values.
$script:report.results += [ordered]@{name='list-status-success';command='contributor-settings';execution='live';status='PASS';
    response=@{result=@{restored=$true;input_state='OFF';expected_width_s='1';
        observed=@{configuration=@{steps=@(@{width_s='1'},@{width_s='17.123456789'})}}}}}
$script:report.results += [ordered]@{name='transient-status';command='contributor-settings';execution='live';status='PASS';
    response=@{result=@{restored=$true;input_state='OFF';expected_level_a='0.2';
        observed=@{configuration=@{level_b_a='0.876543219'}}}}}
Save-Report
""")
    assert result.returncode == 0, result.stdout + result.stderr
    baseline = next(line for line in result.stdout.splitlines() if line.startswith('Settings recovery baseline'))
    assert json.loads(baseline.split(': ', 1)[1])['threshold_v'] == '0.536'
    assert 'keep the terminals isolated' in result.stdout, result.stdout + result.stderr
    assert result.stdout.index(baseline) < result.stdout.index('keep the terminals isolated')
    report_text = (report_dir / 'shareable/report.json').read_text(encoding='utf-8-sig')
    cases = json.loads(report_text)['cases']
    case, slew_case, bus_case, nested_list, recall_case, capture_case, auto_list, list_case, transient_case = cases
    assert auto_list['status'] == 'FAIL' and auto_list['error_code'] == 'readback_mismatch'
    assert auto_list['error_diagnostics'] == {
        'list_phase': 'Automatic readback', 'query': 'LIST:WID? 1', 'step': 1, 'expected': '1',
    }
    assert '0.314159265358979' not in report_text
    assert recall_case['error_code'] == 'readback_mismatch'
    recall = recall_case['error_diagnostics']
    assert recall['list_phase'] == 'Baseline Recall' and recall['query'] == 'LIST:WID? 1'
    assert recall['step'] == 1 and float(recall['expected']) != float(recall['observed'])
    assert capture_case['error_code'] == 'readback_mismatch'
    capture = capture_case['error_diagnostics']
    assert capture['query'] == 'LIST:RANG?' and float(capture['observed']) == 61
    assert capture['software_trigger_write_attempted'] is False
    assert bus_case['error_code'] == 'invalid_range_readback'
    assert bus_case['error_diagnostics']['query'] == 'LIST:RANG?'
    assert float(bus_case['error_diagnostics']['observed']) == 61
    assert nested_list['error_code'] == 'settings_restore_unconfirmed'
    assert nested_list['manual_action_required']
    nested = nested_list['error_diagnostics']['original_error']
    assert nested['error_code'] == 'invalid_response' and nested['query'] == 'LIST:SLEW? 2'
    assert float(nested['observed']) == 0.50001 and float(nested['maximum']) == 0.5
    assert RESOURCE not in report_text
    assert slew_case['status'] == 'FAIL' and slew_case['error_code'] == 'invalid_response'
    diagnostic = slew_case['error_diagnostics']
    assert diagnostic['query'] == 'CURR:SLEW:POS?' and diagnostic['range'] == 'low'
    assert float(diagnostic['observed']) == 0.50001 and float(diagnostic['maximum']) == 0.5
    assert diagnostic['no_settings_written'] is True
    assert list_case['restored'] and list_case['expected_width_s'] == '1'
    assert transient_case['restored'] and transient_case['expected_level_a'] == '0.2'
    assert 'observed' not in list_case and 'observed' not in transient_case
    assert '17.123456789' not in report_text and '0.876543219' not in report_text
    assert case['status'] == 'FAIL' and case['error_code'] == 'settings_restore_unconfirmed'
    assert case['manual_action_required']
    assert '0.536' not in report_text and not (report_dir / 'private').exists()


@pytest.mark.validation_safety
def test_selected_modes_report_actual_checks(run_script, tmp_path):
    # Exercise the real preflight dispatch with a harmless child script, not an interactive VISA run.
    stub = tmp_path / 'check.ps1'
    stub.write_text(
        "param([switch]$BaseOnly, [switch]$ReadbackOnly, [switch]$CrLedSlowRiseOnly)\n"
        "$check = @($PSBoundParameters.Keys)[0]\n"
        "Add-Content -LiteralPath $env:CHECK_LOG -Value $check\n"
        "if ($check -ceq $env:FAIL_CHECK) { exit 1 }\n"
        "exit 0\n", encoding='utf-8')
    result = run_script([], extra_env={'CHECK_SCRIPT': str(stub), 'CHECK_LOG': str(tmp_path / 'calls.txt')},
                        harness="""
# The shared harness has a typed [string]$Scenario parameter (case-insensitive).
$results = @(foreach ($checkCase in @(
    @{modes=@('workflow'); fail=''},
    @{modes=@('measurement-extensions'); fail=''},
    @{modes=@('auxiliary-controls'); fail=''},
    @{modes=@('list-cc'); fail=''},
    @{modes=@('workflow','measurement-extensions','auxiliary-controls','list-cc'); fail=''},
    @{modes=@('cc','workflow'); fail=''},
    @{modes=@('readback','list-cc'); fail=''},
    @{modes=@('cc','readback'); fail=''},
    @{modes=@('cc','readback'); fail='BaseOnly'},
    @{modes=@('cc','readback'); fail='ReadbackOnly'},
    @{modes=@('cr-led','current-slow-rise'); fail=''}
)) {
    $script:report = @{prechecks=@{preflight='NOT RUN'}}
    [IO.File]::WriteAllText($env:CHECK_LOG, '')
    $env:FAIL_CHECK = $checkCase.fail
    $failed = $false
    try {
        Invoke-SelectedPreflight -Modes $checkCase.modes -PreflightScript $env:CHECK_SCRIPT
    } catch {
        $failed = $true
    }
    [ordered]@{status=$script:report.prechecks.preflight; failed=$failed;
        calls=@(Get-Content -LiteralPath $env:CHECK_LOG)}
})
ConvertTo-Json -InputObject $results -Depth 5 -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    results = json.loads(result.stdout)
    assert results == [
        *[{'status': 'NOT RUN', 'failed': False, 'calls': []} for _ in range(5)],
        {'status': 'PASS', 'failed': False, 'calls': ['BaseOnly']},
        {'status': 'PASS', 'failed': False, 'calls': ['ReadbackOnly']},
        {'status': 'PASS', 'failed': False, 'calls': ['BaseOnly', 'ReadbackOnly']},
        {'status': 'FAIL', 'failed': True, 'calls': ['BaseOnly']},
        {'status': 'FAIL', 'failed': True, 'calls': ['BaseOnly', 'ReadbackOnly']},
        {'status': 'PASS', 'failed': False, 'calls': ['CrLedSlowRiseOnly']},
    ]


@pytest.mark.parametrize('windows_powershell', [False, True] if os.name == 'nt' else [False])
@pytest.mark.validation_safety
def test_selected_modes_confirm_preparation_before_start(run_script, windows_powershell):
    # PlanOnly and redirected-input refusal exit before the interactive
    # boundary. Exercise the real start/transition functions without VISA.
    result = run_script([], windows_powershell=windows_powershell, extra_env={
        'FULL_MODES': ','.join(FULL_MODES),
    }, harness="""
$Target = 'itech-it8812c'
$Resource = 'synthetic'
$Backend = 'system'
$SourceVoltageLimitV = 5
$SourceCurrentLimitA = 0.8
$TriggerExternalSetup = 'reviewed fixture'
$ListScratchSlot = 3
$extensionModes = @('measurement-extensions','auxiliary-controls','list-cc')
$featureModes = @('cr-led','current-slow-rise')
function Write-Host([string]$Text) { $script:notices += $Text }
function Read-Host([string]$Prompt) {
    $script:answers += @{name='identify';prompt=$Prompt;notices=@($script:notices)}
    return $script:reply
}
function Read-ValidationAnswer([string]$Prompt, [string]$CaseName, [switch]$DiscardPendingKeys) {
    $script:answers += @{name=$CaseName;prompt=$Prompt;notices=@($script:notices)}
    if ($CaseName -ceq 'identify') { return $script:reply }
    return $script:transitionReply
}
$all = @($env:FULL_MODES -split ',')
$selections = @(foreach ($mode in $all) { @{modes=@($mode);legacy=$false} })
$selections += @(
    @{modes=$all;legacy=$false},
    @{modes=@('readback','auxiliary-controls','list-cc');legacy=$false},
    @{modes=@('cc','readback');legacy=$false},
    @{modes=@('readback');legacy=$true},
    @{modes=@('cc','readback');legacy=$true},
    @{modes=@('readback','auxiliary-controls');legacy=$true},
    @{modes=@('input-timer','workflow');legacy=$false},
    @{modes=@('system-query','cr-led','current-slow-rise');legacy=$false}
)
$results = @(foreach ($selectionCase in $selections) {
    $modes = $selectionCase.modes
    $isolated = @(if ('readback' -in $modes -and -not $selectionCase.legacy) { @{name='fixed-status-cc'} }
                  if ('auxiliary-controls' -in $modes) { @{name='auxiliary-controls-von'} }
                  if ('list-cc' -in $modes) { @{name='list-cc-settings'} })
    $script:notices = @()
    $script:answers = @()
    $script:reply = ''
    $script:transitionReply = ''
    $connected = Test-SourceConnectedTrials $modes
    $ack = Confirm-OperatorStart $modes $isolated $connected
    if ($null -eq $ack -or $ack -cne '') { throw 'Initial Enter did not authorize the run.' }
    $confirmed = $false
    foreach ($item in $isolated) {
        $confirmed = Confirm-IsolatedBatch $confirmed $connected $item.name
        if (-not $confirmed) { throw 'Isolation authorization missing.' }
    }
    @{modes=$modes;legacy=$selectionCase.legacy;answers=@($script:answers);connected=$connected}
})
# Cancellation must fail at the physical transition and not authorize settings.
$script:transitionReply = 'cancel'
$script:report = @{results=@([ordered]@{name='fixed-status-cc';status='NOT RUN'})}
try {
    $null = Confirm-IsolatedBatch $false $true 'fixed-status-cc'
    throw 'Cancelled transition accepted.'
} catch {
    if ($script:report.results[0].error_code -cne 'operator_confirmation_required') { throw }
}
ConvertTo-Json -InputObject $results -Depth 8 -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    selections = json.loads(result.stdout)
    assert len(selections) == len(FULL_MODES) + 8
    assert [item['modes'] for item in selections[:len(FULL_MODES)]] == [[mode] for mode in FULL_MODES]
    for item in selections:
        modes = set(item['modes'])
        answers = item['answers']
        connected = bool(modes & (set(FULL_MODES[:9]) | {
            'trigger', 'input-timer', 'protection', 'sequence', 'workflow',
        }))
        isolated = bool(modes & {'auxiliary-controls', 'list-cc'} or
                        'readback' in modes and not item['legacy'])
        assert item['connected'] is connected
        assert len(answers) == 1 + int(connected and isolated)
        assert answers[0]['name'] == 'identify'
        notices = '\n'.join(answers[0]['notices'])
        assert ('Confirm the external source is manually set' in notices) is connected
        if 'list-cc' in modes:
            assert 'empty working LIST' in notices
        assert ('Input Timer:' in notices) == ('input-timer' in modes)
        assert ('Workflow:' in notices) == ('workflow' in modes)
        assert ('10 s hardware cutoff' in notices) == bool(modes & {'input-timer', 'workflow'})
        assert ('Sequence:' in notices) == ('sequence' in modes)
        assert ('EXTERNAL Trigger equipment' in notices) == ('trigger' in modes)
        assert ('Trigger preparation may disable CR-LED' in notices) == ('trigger' in modes)
        assert ('The original CR-LED state, operating mode and dynamic configurations are not restored.' in notices) == (
            'trigger' in modes
        )
        assert ('Protection:' in notices) == ('protection' in modes)
        assert ('Average count 2 measurement baseline' in notices) is connected
        assert ('Average count may be set to 8' in notices) == ('measurement-extensions' in modes)
        assert ('Scratch Slot 3' in notices) == ('list-cc' in modes)
        assert ('Automatic Readback temporarily' in notices) == (
            'readback' in modes and not item['legacy']
        )
        assert ('Physically disconnect the source and DUT before pressing Enter' in notices) == (
            isolated and not connected
        )
        if connected and isolated:
            assert 'Physically disconnect the source and DUT now' in answers[1]['prompt']
            assert 'OVERWRITE' not in answers[1]['prompt'] and 'ISOLATED' not in answers[1]['prompt']


SELECTED_LOOP_SCENARIOS = ['success', 'mixed', 'baseline_mismatch', 'trial_failure', 'restore_mismatch']


@pytest.fixture(scope="module")
def selected_loop_batch(tmp_path_factory):
    # Execute the real selected-mode loop with controlled CLI responses.
    # Timer, both Workflow loads and Sequence must proceed after the initial
    # authorization without another Read-Host/Read-ValidationAnswer call.
    cases = SELECTED_LOOP_SCENARIOS
    results = _script_runner(tmp_path_factory.mktemp("selected_loop_batch"))(
        [], batch=cases, harness="""
$source = (Join-Path (Get-Location) 'scripts/live-cli-check.ps1')
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $source, [ref]$null, [ref]$null)
$loop = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.ForStatementAst] -and
        $node.Extent.Text.StartsWith('for ($i = 1; $i -le $planned.Count; $i++)')
}, $true)
if ($null -eq $loop) { throw 'Selected-mode execution loop was not found.' }

$planned = @(
    @{name='identify';command='identify';args=@()},
    @{name='input-state';command='input-state';args=@()},
    @{name='measure-off';command='measure';args=@()},
    @{name='validation-average-original';command='average-status';args=@('--hardware-validation','readback');
      execution='live';expected=@{state_source='instrument_readback'};average_snapshot=$true},
    @{name='validation-average-baseline';command='set-average';args=@('--hardware-validation','measurement-extensions','--count','2','--confirm');
      execution='live';expected=@{average_count=2};average_baseline=$true},
    @{name='timer-setup';command='set-input-timer';args=@()},
    @{name='timer-enable';command='input-timer-enable';args=@()},
    @{name='timer-status-off';command='input-timer-status';args=@()},
    @{name='timer-on';command='input-on';args=@()},
    @{name='timer-expiry';command='input-timer-status';args=@()},
    @{name='timer-off';command='input-off';args=@()},
    @{name='timer-disable';command='input-timer-disable';args=@()},
    @{name='timer-status-disabled';command='input-timer-status';args=@()},
    @{name='timer-final-state';command='input-state';args=@()},
    @{name='workflow-cc-timed-load';command='cc-timed-load';args=@();workflow_load=$true},
    @{name='workflow-cc-discharge';command='cc-discharge';args=@();workflow_load=$true},
    @{name='sequence';command='sequence';args=@()},
    @{name='validation-average-restore';command='set-average';args=@('--hardware-validation','measurement-extensions','--count','2','--confirm');
      execution='live';average_end=$true}
)
$averageOriginal = $null
$averageChangeAttempted = $false
$script:averageWrites = @()
if ($Scenario -ceq 'mixed') {
    $planned[-1] = @{name='measurement-extensions-average';command='set-average';
        args=@('--hardware-validation','measurement-extensions','--count','8','--confirm');
        execution='live';expected=@{average_count=8};average_end=$true}
}
$script:report = @{
    results=@(foreach ($step in $planned[1..($planned.Count - 1)]) {
        [ordered]@{name=$step.name;status='NOT RUN'}
    })
    prechecks=@{input_off='NOT RUN'}
    sequence_input_off_unconfirmed=$false
}
$script:calls = @()
$script:answers = @()
$timerSelected = $true
$workflowSelected = $true
$sequenceSelected = $true
$traceSelected = $false
$triggerSelected = $false
$protectionSelected = $false
$readbackSelected = $false
$watch = [Diagnostics.Stopwatch]::StartNew()
$TimerSeconds = '5'
$perCommandDeadlineMs = 30000
$traceStartDeadlineMs = 120000
$readbackSelection = $null
$isolatedBatchConfirmed = $false
$triggerCompleted = $false
$inputOnAttempted = $false
$timerEnableAttempted = $false
$timerPowered = $false
$transientEnableAttempted = $false
$slowRiseEnableAttempted = $false
$activeTransientScope = $null
$slowRiseCleanup = @()
function Write-Host([string]$Text) {}
function Read-Host([string]$Prompt) { throw "Unexpected extra Read-Host prompt: $Prompt" }
function Read-ValidationAnswer([string]$Prompt, [string]$CaseName, [switch]$DiscardPendingKeys) {
    throw "Unexpected extra operator confirmation: $CaseName"
}
function Assert-Runtime($Response, [string]$Name) {
    if ($Response.ok -ne $true) { throw "Unexpected command failure: $Name" }
}
function Assert-InputOff($Response, [string]$Name) {
    if ($Response.result.input_state -cne 'OFF') { throw "Input was not OFF: $Name" }
}
function Invoke-TimerExpiry($Step) {
    $script:calls += 'timer-expiry'
    ($script:report.results | Where-Object { $_.name -ceq $Step.name }).status = 'PASS'
}
function Confirm-TimerExpiry { $script:calls += 'timer-final-confirmed' }
function Confirm-WorkflowLoad([string]$CaseName) { $script:calls += "workflow:$CaseName" }
function Save-SequenceEvidence($Entry, $Result) {
    $script:calls += 'sequence-evidence'
    $script:report.sequence_input_off_unconfirmed = -not (
        $Result.input_state -ceq 'OFF' -and $Result.cleanup.off_confirmed -eq $true
    )
}
function Invoke-LiveCommand([string]$Command, [string]$CaseName, [string[]]$ExtraArgs,
                            [int]$DeadlineMs, [string]$ExpectedError, [switch]$AllowCrHandoff) {
    $script:calls += "command:$CaseName"
    $payload = @{input_state='OFF'}
    switch ($CaseName) {
        'validation-average-original' {
            $payload.validation_only = $true
            $payload.validation_scope = 'readback'
            $payload.state_source = 'instrument_readback'
            $payload.average_count = 14
        }
        { $_ -cin @('validation-average-baseline','validation-average-restore','measurement-extensions-average') } {
            $count = [int]$ExtraArgs[[Array]::IndexOf($ExtraArgs, '--count') + 1]
            $script:averageWrites += $count
            $payload.validation_only = $true
            $payload.validation_scope = 'measurement-extensions'
            $payload.average_count = if ($Scenario -ceq 'baseline_mismatch' -and $count -eq 2) { 14 }
                elseif ($Scenario -ceq 'restore_mismatch' -and $count -eq 14) { 2 } else { $count }
        }
        'workflow-cc-timed-load' {
            if ($Scenario -ceq 'trial_failure') { throw 'Simulated failed Workflow trial' }
        }
        'timer-status-off' {
            $payload.seconds = 5
            $payload.enabled = $true
        }
        'timer-on' {
            $payload.input_state = 'ON'
            $payload.timer_timing = @{on_write_started_ns=1000000000L;on_confirmed_ns=1100000000L}
        }
        'timer-status-disabled' {
            $payload.seconds = 5
            $payload.enabled = $false
        }
        'sequence' {
            $payload = @{
                input_state='OFF'
                completed_steps=7
                measurements=@(@{voltage_v=5;current_a=0.1;power_w=0.5})
                input_states=@{input_state=@('ON','OFF')}
                cleanup=@{off_confirmed=$true;attempted=$true}
                failed_step=$null
                original_error=@{code=$null}
            }
        }
    }
    return @{ok=$true;result=$payload}
}
$failure = $null
try { Invoke-Expression $loop.Extent.Text } catch { $failure = $_.Exception.Message }
@{
    calls=$script:calls
    average_writes=$script:averageWrites
    average_pending=$averageChangeAttempted
    failure=$failure
    answers=$script:answers
    timer_powered=$timerPowered
    timer_enabled=$timerEnableAttempted
    input_on_attempted=$inputOnAttempted
    sequence_off_unconfirmed=$script:report.sequence_input_off_unconfirmed
} | ConvertTo-Json -Depth 8 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario', SELECTED_LOOP_SCENARIOS)
@pytest.mark.validation_safety
def test_selected_execution_loop_has_no_repeated_operator_prompts(selected_loop_batch, scenario):
    result = selected_loop_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence['answers'] == []
    success = scenario in ('success', 'mixed')
    interrupted = scenario in ('baseline_mismatch', 'trial_failure')
    assert evidence['average_writes'] == ([2] if interrupted else [2, 8 if scenario == 'mixed' else 14])
    assert evidence['average_pending'] is not success
    assert (evidence['failure'] is None) is success
    if interrupted:
        assert 'command:validation-average-restore' not in evidence['calls']
        assert 'command:measurement-extensions-average' not in evidence['calls']
        if scenario == 'baseline_mismatch':
            assert 'command:timer-on' not in evidence['calls']
        else:
            assert 'command:workflow-cc-timed-load' in evidence['calls']
            assert 'command:workflow-cc-discharge' not in evidence['calls']
        return
    calls = evidence['calls']
    assert calls.index('command:validation-average-baseline') < calls.index('command:timer-on')
    final = 'measurement-extensions-average' if scenario == 'mixed' else 'validation-average-restore'
    assert calls.index('command:sequence') < calls.index(f'command:{final}')
    assert evidence['timer_powered'] is False
    assert evidence['timer_enabled'] is False
    assert evidence['input_on_attempted'] is False
    assert evidence['sequence_off_unconfirmed'] is False
    calls = evidence['calls']
    assert calls.count('timer-expiry') == 1
    assert calls.count('timer-final-confirmed') == 1
    assert calls.count('workflow:workflow-cc-timed-load') == 1
    assert calls.count('workflow:workflow-cc-discharge') == 1
    assert calls.count('sequence-evidence') == 1
    assert 'command:timer-on' in calls and 'command:timer-off' in calls
    assert 'command:sequence' in calls


@pytest.mark.parametrize('git_unavailable', [False, True])
def test_system_query_focused_plan(run_script, tmp_path, git_unavailable):
    flags = ['-Modes', 'system-query', '-PlanOnly']
    # Exercise a failing Git lookup without touching the real checkout.
    env = {'GIT_DIR': str(tmp_path / 'missing-git-dir')} if git_unavailable else {}
    if git_unavailable:
        flags += ['-DebugArtifacts']
    result = run_script(flags, extra_env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
    report = json.loads(path.read_text(encoding='utf-8-sig'))
    expected_head = None
    if not git_unavailable and shutil.which('git') and (ROOT / '.git').exists():
        expected_head = subprocess.run(
            ['git', '-C', str(ROOT), 'rev-parse', 'HEAD'],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        assert re.fullmatch(r'[0-9a-f]{40}', expected_head)
    expected_version = re.search(
        r'^version\s*=\s*"([^"]+)"', (ROOT / 'pyproject.toml').read_text(encoding='utf-8'),
        re.MULTILINE,
    ).group(1)
    assert report['git_head'] == expected_head
    assert report['package_version'] == expected_version
    assert report['artifact_mode'] == ('debug' if git_unavailable else 'minimal')
    summary = path.with_name('summary.md').read_text(encoding='utf-8-sig')
    assert f"Git HEAD: {expected_head or 'N/A'}" in summary
    assert f"Package version: {expected_version}" in summary
    assert RESOURCE not in summary and str(tmp_path) not in summary
    assert_validation_average_plan({case['name']: case for case in report['cases']}, False)
    cases = report['cases'][2:]
    assert [case['command'] for case in cases] == ['scpi-version', 'display-mode', 'error']
    assert all(case['arguments'] == ['--hardware-validation', 'system-query'] for case in cases)
