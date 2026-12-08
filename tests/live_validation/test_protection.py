"""Protection validation, operator gates and restoration contracts."""
import json
from pathlib import Path
import re
import sys

import pytest

from ._support import RESOURCE, _script_runner, assert_validation_average_plan


def test_protection_explicit_mode_report_without_visa(run_script):
    result = run_script(['-Modes', 'protection'])
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'requires an interactive console' in result.stdout
    paths = re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)
    assert len(paths) == 1, result.stdout + result.stderr
    path = Path(paths[0])
    text = path.read_text(encoding='utf-8-sig')
    report = json.loads(text)
    assert report['overall_status'] == 'BLOCKED' and report['prechecks']['plan'] == 'PASS'
    assert report['hardware_touched'] is False and RESOURCE not in text
    assert not (path.parents[1] / 'private').exists()
    assert report['declared_source_limits']['voltage_v'] == 5
    assert report['declared_source_limits']['current_a'] == 0.8
    assert report['protection_trials'] == {
        trial: 'NOT RUN' for trial in ('software-current', 'software-power', 'hardware-power')
    }
    cases = {case['name']: case for case in report['cases']}
    assert list(cases)[:2] == ['input-state', 'measure-off']
    assert_validation_average_plan(cases, True)
    assert list(cases)[4:8] == [
        'protection-start-state', 'protection-prepare-cc',
        'protection-prepare-cc-readback', 'protection-software-current-original',
    ]
    assert cases['protection-prepare-cc']['arguments'] == ['--current', '0.20', '--range', 'low']
    assert cases['protection-prepare-cc-readback']['arguments'] == ['--hardware-validation', 'readback']
    assert all(name.startswith('protection-') for name in list(cases)[4:-1])
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    assert report['summary_counts']['total'] == report['summary_counts']['not_run'] == len(cases)
    for trial in ('software-current', 'software-power', 'hardware-power'):
        prefix = f'protection-{trial}'
        assert cases[f'{prefix}-cc']['arguments'][:2] == ['--current', '0.20']
        assert cases[f'{prefix}-on']['command'] == 'operator-observation'
        assert cases[f'{prefix}-on']['condition']
        assert cases[f'{prefix}-trial']['arguments'] == [
            '--hardware-validation', 'protection', '--confirm', '--protection-trial', trial,
        ]
        assert cases[f'{prefix}-off']['command'] == 'input-off'
        assert '--events' in cases[f'{prefix}-events']['arguments']
        assert cases[f'{prefix}-final']['command'] == 'protection-status'
        if trial.startswith('software-'):
            assert cases[f'{prefix}-source-off']['command'] == 'operator-observation'
            assert (list(cases).index(f'{prefix}-source-off') < list(cases).index(f'{prefix}-restore-settings')
                    < list(cases).index(f'{prefix}-restore-cc') < list(cases).index(f'{prefix}-clear')
                    < list(cases).index(f'{prefix}-final'))
        else:
            assert f'{prefix}-clear' not in cases
            assert cases[f'{prefix}-baseline-on']['command'] == 'operator-observation'
            assert cases[f'{prefix}-baseline-on']['condition']
            assert cases[f'{prefix}-baseline-trial']['arguments'] == [
                '--hardware-validation', 'protection', '--confirm', '--protection-trial',
                'hardware-power-baseline',
            ]
            assert cases[f'{prefix}-baseline-off']['command'] == 'input-off'
            baseline_start = list(cases).index(f'{prefix}-cc') + 1
            assert list(cases)[baseline_start:baseline_start + 5] == [
                f'{prefix}-{step}' for step in ('baseline-on', 'baseline-trial', 'baseline-off', 'set', 'on')
            ]
    for group in ('software-power', 'hardware-power'):
        assert cases[f'protection-default-{group}-set']['arguments'][-2:] == ['--restore-defaults', group]


PROTECTION_GATE_CASES = [
    ('cw', ['start-state', 'prepare-cc', 'prepare-cc-readback', 'software-current-original'], None),
    ('readback-cc', ['software-current-original'], None),
    ('on', ['start-state'], 'input_not_off'),
    ('short-on', ['start-state'], 'unsafe_mode'),
    ('readback-short-unknown', [], 'unsafe_mode'),
    ('list', ['start-state'], 'unsafe_mode'),
    ('mismatch', ['start-state', 'prepare-cc', 'prepare-cc-readback'], 'readback_mismatch'),
]


@pytest.fixture(scope="module")
def protection_gate_batch(tmp_path_factory):
    cases = [scenario for scenario, _, _ in PROTECTION_GATE_CASES]
    results = _script_runner(tmp_path_factory.mktemp("protection_gate_batch"))(
        [], batch=cases, harness="""
$script:protectionTrials = @(@{name='software-current'})
$script:calls = @()
$names = @('start-state','prepare-cc','prepare-cc-readback','software-current-original')
$script:report = @{protection_trials=@{};results=@(
    $names | ForEach-Object { [ordered]@{name="protection-$_";status='NOT RUN'} }
)}
function Invoke-ProtectionStep([string]$Name) {
    $script:calls += $Name.Substring('protection-'.Length)
    switch ($Name) {
        'protection-start-state' {
            return @{result=@{
                active_mode=$(if ($Scenario -eq 'list') { 'list' } else { 'fixed' })
                function='CW';input_state=$(if ($Scenario -eq 'on') { 'ON' } else { 'OFF' })
                short_state=$(if ($Scenario -eq 'short-on') { 'ON' } else { 'OFF' })
            }}
        }
        'protection-prepare-cc-readback' {
            return @{result=@{active_mode='fixed';function='CC';range='low';input_state='OFF'
                state_source='instrument_readback'
                current_a=$(if ($Scenario -eq 'mismatch') { '0.3' } else { '0.20' })
            }}
        }
        'protection-software-current-original' { throw 'SNAPSHOT' }
    }
}
$initial = switch ($Scenario) {
    'readback-cc' { @{active_mode='fixed';function='CC';input_state='OFF';short_state='OFF'} }
    'readback-short-unknown' { @{active_mode='fixed';function='CV';input_state='OFF'} }
}
try { Invoke-ProtectionValidation $initial }
catch {
    $failure = $script:report.results | Where-Object { $_.status -eq 'FAIL' }
    if ($_.Exception.Message -ne 'SNAPSHOT' -and -not $failure) { throw }
}
@{calls=$script:calls;error_code=$failure.error_code} | ConvertTo-Json -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario,calls,code', PROTECTION_GATE_CASES)
@pytest.mark.validation_safety
def test_protection_gates_snapshot_on_fixed_cc_and_input_off(protection_gate_batch, scenario, calls, code):
    result = protection_gate_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout.splitlines()[-1]) == {'calls': calls, 'error_code': code}

@pytest.mark.validation_safety
def test_protection_defaults_refusal_leaves_restore_not_run(run_script, tmp_path):
    fake_cli = tmp_path / 'fake_protection_cli.py'
    fake_cli.write_text(
        'import json, sys\n'
        'if sys.argv[1] == "protection-status":\n'
        '    result = {"visa": {"library": "fake", "manufacturer": "fake"}, "input_state": "OFF"}\n'
        '    print(json.dumps({"ok": True, "result": result}))\n'
        '    sys.exit()\n'
        'details = {"default_rejected_before_write": True, "input_state": "OFF", "confirmed": {},\n'
        '           "unconfirmed": [], "not_attempted": ["hardware_power_limit"]}\n'
        'print(json.dumps({"ok": False, "error": {"code": "invalid_response", "details": details}}))\n'
        'sys.exit(3)\n', encoding='utf-8')
    result = run_script([], extra_env={
        'FAKE_PROTECTION_PYTHON': sys.executable, 'FAKE_PROTECTION_CLI': str(fake_cli),
    }, harness="""
$script:protectionTrials = @()
$script:protectionTrusted = $true
$script:expectedLibrary = 'fake'
$script:expectedManufacturer = 'fake'
$script:watch = [Diagnostics.Stopwatch]::StartNew()
$script:totalDeadlineMs = 900000
$script:protectionPlans = @(foreach ($group in @('software-power','hardware-power')) {
    @{name="protection-default-$group-original";command='protection-status';args=@()}
    @{name="protection-default-$group-set";command='protection-set';args=@()}
})
$script:report = @{results=@(foreach ($name in @('start-state','prepare-cc','prepare-cc-readback')) {
    [ordered]@{name="protection-$name";status='NOT RUN'}
}) + @(foreach ($step in $script:protectionPlans) {
    [ordered]@{name=$step.name;status='NOT RUN'}
})}
function New-CliProcessInfo([string[]]$Arguments) {
    $start = [Diagnostics.ProcessStartInfo]::new($env:FAKE_PROTECTION_PYTHON)
    $start.Arguments = '"{0}" {1}' -f $env:FAKE_PROTECTION_CLI, $Arguments[2]
    $start.UseShellExecute = $false
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    return $start
}
function Restore-Protection { throw 'Unexpected restore after a read-only refusal.' }
Invoke-ProtectionValidation @{active_mode='fixed';function='CC';input_state='OFF';short_state='OFF'}
$defaults = $script:report.results | Where-Object { $_.name -like 'protection-default-*' }
@{statuses=@($defaults | ForEach-Object { $_.status }); codes=@($defaults.error_code);
  off_unconfirmed=$script:report.protection_input_off_unconfirmed} | ConvertTo-Json -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence == {
        'statuses': ['PASS', 'NOT RUN', 'PASS', 'NOT RUN'],
        'codes': ['protection_default_out_of_bounds'] * 2,
        'off_unconfirmed': False,
    }


@pytest.mark.validation_safety
def test_protection_prompts_only_for_physical_source_transitions(run_script):
    # Use the real Protection orchestrator and powered-trial function with
    # fake command results. No VISA, console or elapsed loading is involved.
    result = run_script([], harness="""
$script:protectionTrials = @(
    @{name='software-current';settings=@{current=1};flags=@('OC','PS')},
    @{name='software-power';settings=@{power=1};flags=@('OP','PS')},
    @{name='hardware-power';settings=@{limit=1};flags=@()}
)
$names = @('start-state','prepare-cc','prepare-cc-readback',
    'software-current-source-off','software-power-source-off',
    'hardware-power-baseline-on','hardware-power-baseline-trial','hardware-power-baseline-off')
foreach ($trial in $script:protectionTrials) {
    foreach ($suffix in @('cc','restore-cc','on','trial','off','restore-guard','restore-settings','clear','final')) {
        $names += "$($trial.name)-$suffix"
    }
}
$script:protectionScope = @('--hardware-validation','protection')
function Read-ValidationAnswer([string]$Prompt, [string]$CaseName, [switch]$DiscardPendingKeys) {
    $script:calls += "prompt:$CaseName"
    if ($CaseName -ceq $script:cancelAt) { return 'cancel' }
    return ''
}
function Invoke-ProtectionStep([string]$Name, [string[]]$ArgsOverride, [switch]$Cleanup, [switch]$AllowDefaultRefusal) {
    $script:calls += $Name
    $settings = [pscustomobject]@{current='0.30';power='2';limit='3'}
    $fixedCc = @{range='low';current_a='0.20'}
    if ($Name -like '*-original' -or $Name -like '*-final') {
        return @{ok=$true;result=@{fixed_cc=$fixedCc;settings=$settings;input_state='OFF';condition=@{raw=0;flags=@()}}}
    }
    if ($Name -like 'protection-default-*-set') { return @{ok=$false} }
    if ($Name -ceq 'protection-software-current-trial') {
        return @{result=@{input_state='OFF';condition=@{flags=@('OC','PS')}}}
    }
    if ($Name -ceq 'protection-software-power-trial') {
        return @{result=@{input_state='OFF';condition=@{flags=@('OP','PS')}}}
    }
    if ($Name -ceq 'protection-hardware-power-baseline-trial') {
        return @{result=@{input_state='ON';condition=@{flags=@()};voltage_v=5;current_a=0.20;calculated_power_w=1}}
    }
    if ($Name -ceq 'protection-hardware-power-trial') {
        return @{result=@{input_state='ON';condition=@{flags=@()};voltage_v=5;calculated_power_w=0.50}}
    }
    return @{ok=$true;result=@{input_state='OFF'}}
}
$results = @(foreach ($cancelCase in @('', 'protection-software-current-source-off', 'protection-software-power-on')) {
    $script:cancelAt = $cancelCase
    $script:report = @{protection_trials=@{};protection_input_off_unconfirmed=$false;
        results=@(foreach ($name in $names) { [ordered]@{name="protection-$name";status='NOT RUN'} })}
    $script:protectionTrusted = $true
    $script:calls = @()
    try {
        Invoke-ProtectionValidation @{active_mode='fixed';function='CC';input_state='OFF';short_state='OFF'}
        if ($cancelCase) { throw 'Cancelled source transition accepted.' }
    } catch {
        $failed = $script:report.results | Where-Object { $_.name -ceq $cancelCase }
        if (-not $cancelCase -or $failed.error_code -cne 'confirmation_required') { throw }
    }
    @{cancel=$cancelCase;calls=$script:calls;trials=$script:report.protection_trials;
      observations=@($script:report.results | Where-Object { $_.name -like '*-on' -or $_.name -like '*-source-off' })}
})
ConvertTo-Json -InputObject $results -Depth 6 -Compress
""")
    assert result.returncode == 0, result.stdout + result.stderr
    evidence, cancelled_off, cancelled_on = json.loads(result.stdout.splitlines()[-1])
    assert 'protection-software-current-clear' not in cancelled_off['calls']
    assert 'protection-software-power-trial' not in cancelled_off['calls']
    assert 'protection-software-power-trial' not in cancelled_on['calls']
    assert 'protection-hardware-power-baseline-trial' not in cancelled_on['calls']
    calls = evidence['calls']
    assert [call for call in calls if call.startswith('prompt:')] == [
        'prompt:protection-software-current-source-off',
        'prompt:protection-software-power-on',
        'prompt:protection-software-power-source-off',
        'prompt:protection-hardware-power-baseline-on',
    ]
    for trial in ('software-current', 'software-power'):
        prefix = f'protection-{trial}'
        assert calls.index(f'{prefix}-trial') < calls.index(f'prompt:{prefix}-source-off')
        assert (calls.index(f'prompt:{prefix}-source-off') < calls.index(f'{prefix}-restore-settings')
                < calls.index(f'{prefix}-clear') < calls.index(f'{prefix}-final'))
    assert calls.index('prompt:protection-software-power-on') < calls.index('protection-software-power-trial')
    assert calls.index('prompt:protection-hardware-power-baseline-on') < calls.index(
        'protection-hardware-power-baseline-trial')
    assert calls.index('protection-hardware-power-baseline-off') < calls.index('protection-hardware-power-trial')
    assert evidence['trials'] == dict.fromkeys(('software-current', 'software-power', 'hardware-power'), 'PASS')
    assert {entry['name']: entry['status'] for entry in evidence['observations']} == {
        'protection-software-current-on': 'SKIP', 'protection-software-current-source-off': 'PASS',
        'protection-software-power-on': 'PASS', 'protection-software-power-source-off': 'PASS',
        'protection-hardware-power-baseline-on': 'PASS', 'protection-hardware-power-on': 'SKIP',
    }


PROTECTION_RESTORE_SCENARIOS = ['cancel', 'success', 'persistent', 'late-clean', 'untrusted', 'unexpected-on', 'unexpected-on-off', 'final-fault']


@pytest.fixture(scope="module")
def protection_restore_batch(tmp_path_factory):
    # Real finally/restore path; only command exchanges and operator input are fake.
    cases = PROTECTION_RESTORE_SCENARIOS
    results = _script_runner(tmp_path_factory.mktemp("protection_restore_batch"))(
        [], batch=cases, harness="""
$script:protectionTrials = @(
    @{name='software-current';settings=[ordered]@{current=1};flags=@('OC','PS')}
)
$script:protectionScope = @('--hardware-validation','protection')
$script:protectionTrusted = $true
$script:report = @{
    protection_trials=@{}
    protection_input_off_unconfirmed=$false
    protection_restore_unconfirmed=$false
    results=@(foreach ($name in @(
        'start-state','prepare-cc','prepare-cc-readback',
        'software-current-original','software-current-cc','software-current-on',
        'software-current-set','software-current-trial','software-current-off','software-current-events',
        'software-current-source-off','software-current-clear',
        'software-current-restore-guard','software-current-restore-settings',
        'software-current-restore-cc','software-current-final'
    )) { [ordered]@{name="protection-$name";status='NOT RUN'} })
}
$script:calls = @()
function Read-ValidationAnswer([string]$Prompt, [string]$CaseName, [switch]$DiscardPendingKeys) {
    $script:calls += "prompt:$CaseName"
    if ($Scenario -ceq 'cancel') { return 'cancel' }
    return ''
}
function Invoke-ProtectionStep([string]$Name, [string[]]$ArgsOverride,
                               [switch]$Cleanup, [switch]$AllowDefaultRefusal) {
    $script:calls += $Name
    if ($PSBoundParameters.ContainsKey('ArgsOverride')) {
        $script:restoreArguments = @($ArgsOverride)
    }
    $entry = $script:report.results | Where-Object { $_.name -ceq $Name }
    $settings = [pscustomobject]@{current='0.30'}
    $fixedCc = [pscustomobject]@{range='low';current_a=$(if ($Scenario -ceq 'cancel') {'0.20'} else {'0.10'})}
    if ($Name -like 'protection-default-*-original') {
        return @{ok=$true;result=@{settings=$settings;fixed_cc=$fixedCc}}
    }
    if ($Name -like 'protection-default-*-set') { return @{ok=$false} }
    if ($Name -ceq 'protection-software-current-clear' -and $Scenario -cin @('persistent','late-clean','untrusted','unexpected-on','unexpected-on-off')) {
        if ($Scenario -ceq 'untrusted') { $script:protectionTrusted = $false }
        if ($Scenario -ceq 'unexpected-on') { $script:report.protection_input_off_unconfirmed = $true }
        $code = if ($Scenario -ceq 'untrusted') { 'query_failed' }
            elseif ($Scenario -cin @('unexpected-on','unexpected-on-off')) { 'protection_clear_unexpected_on' }
            else { 'protection_still_active' }
        Fail-Case $Name $code 'Synthetic Clear failure.'
    }
    $payload = switch ($Name) {
        'protection-software-current-original' {
            @{input_state='OFF';fixed_cc=$fixedCc;settings=$settings}
        }
        'protection-software-current-set' {
            @{input_state='OFF';settings=[pscustomobject]@{current='1'}}
        }
        'protection-software-current-trial' {
            @{input_state='OFF';current_a=0.20;condition=@{flags=@('OC','PS')}}
        }
        'protection-software-current-events' {
            @{input_state='OFF';events=@()}
        }
        'protection-software-current-restore-guard' {
            @{input_state='OFF'}
        }
        'protection-software-current-restore-settings' {
            @{input_state='OFF';settings=$settings}
        }
        'protection-software-current-cc' { @{input_state='OFF'} }
        'protection-software-current-restore-cc' { @{input_state='OFF'} }
        'protection-software-current-clear' { @{input_state='OFF';condition=@{raw=0;flags=@()}} }
        'protection-software-current-final' {
            $flags = if ($Scenario -cin @('persistent','final-fault')) { @('OC','PS') } else { @() }
            @{input_state='OFF';fixed_cc=$fixedCc;settings=$settings;condition=@{raw=$(if ($flags) {8194} else {0});flags=@($flags)}}
        }
        default { throw "Unexpected Protection exchange: $Name" }
    }
    $entry.status = 'PASS'
    $entry.protection_state = $payload.input_state
    $script:report.protection_input_off_unconfirmed = $payload.input_state -cne 'OFF'
    return @{ok=$true;result=$payload}
}
try {
    Invoke-ProtectionValidation @{
        active_mode='fixed';function='CC';input_state='OFF';short_state='OFF'
    }
    if ($Scenario -cne 'success') { throw 'Expected the Protection trial to stop.' }
} catch {
    $script:caught = $_.Exception.Message
}
$sourceOff = $script:report.results | Where-Object { $_.name -ceq 'protection-software-current-source-off' }
$clear = $script:report.results | Where-Object { $_.name -ceq 'protection-software-current-clear' }
$restoreNames = @('protection-software-current-restore-guard',
                  'protection-software-current-restore-settings',
                  'protection-software-current-final')
$restoreStatuses = @{}
foreach ($name in $restoreNames) {
    $entry = $script:report.results | Where-Object { $_.name -ceq $name }
    $restoreStatuses[$name] = $entry.status
}
@{
    caught=$script:caught
    source_off_status=$sourceOff.status
    source_off_error=$sourceOff.error_code
    clear_status=$clear.status
    restore_unconfirmed=$script:report.protection_restore_unconfirmed
    restore_input_off_unconfirmed=$script:report.protection_input_off_unconfirmed
    restore_statuses=$restoreStatuses
    restore_arguments=$script:restoreArguments
    calls=$script:calls
    trial_status=$script:report.protection_trials['software-current']
} | ConvertTo-Json -Depth 8 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario', PROTECTION_RESTORE_SCENARIOS)
@pytest.mark.validation_safety
def test_protection_cancel_restores_original_settings(protection_restore_batch, scenario):
    result = protection_restore_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    if scenario != 'cancel':
        prefix = 'protection-software-current'
        calls = evidence['calls']
        assert calls.count(f'{prefix}-clear') == 1
        assert (calls.index(f'prompt:{prefix}-source-off') < calls.index(f'{prefix}-restore-guard')
                < calls.index(f'{prefix}-restore-settings') < calls.index(f'{prefix}-restore-cc')
                < calls.index(f'{prefix}-clear'))
        if scenario in {'untrusted', 'unexpected-on'}:
            assert f'{prefix}-final' not in calls
            assert evidence['restore_unconfirmed'] is True
        else:
            assert calls.index(f'{prefix}-clear') < calls.index(f'{prefix}-final')
            assert evidence['restore_unconfirmed'] is False
            expected_final = 'FAIL' if scenario in {'persistent', 'final-fault'} else 'PASS'
            assert evidence['restore_statuses'][f'{prefix}-final'] == expected_final
        assert evidence['trial_status'] == ('PASS' if scenario == 'success' else 'FAIL')
        assert evidence['clear_status'] == ('PASS' if scenario in {'success', 'final-fault'} else 'FAIL')
        if scenario in {'late-clean', 'unexpected-on-off'}:
            assert evidence['caught'] == 'Synthetic Clear failure.'
        return
    assert evidence['caught'] == 'The operator did not confirm the Protection step.'
    assert evidence['source_off_status'] == 'FAIL'
    assert evidence['source_off_error'] == 'confirmation_required'
    assert evidence['clear_status'] == 'NOT RUN'
    assert evidence['restore_unconfirmed'] is False
    assert evidence['restore_input_off_unconfirmed'] is False
    assert evidence['restore_statuses'] == {
        'protection-software-current-restore-guard': 'PASS',
        'protection-software-current-restore-settings': 'PASS',
        'protection-software-current-final': 'PASS',
    }
    assert evidence['restore_arguments'] == [
        '--hardware-validation', 'protection', '--confirm', '--current', '0.30',
    ]
    assert evidence['calls'][-3:] == [
        'protection-software-current-restore-guard',
        'protection-software-current-restore-settings',
        'protection-software-current-final',
    ]


PROTECTION_ORIGINAL_LIMITS = ["250", "260"]


@pytest.fixture(scope="module")
def protection_default_batch(tmp_path_factory):
    # R04/R05: the standard numeric limit remains 250 W, but the IT8812C
    # may already have its 260 W MAX selected before the isolated trial.
    # Existing tests checked MAX writes/readbacks, not the real PS restore
    # arguments for an original 260 W setting.
    cases = PROTECTION_ORIGINAL_LIMITS
    results = _script_runner(tmp_path_factory.mktemp("protection_default_batch"))(
        [], batch=cases, harness="""
$script:protectionScope = @('--hardware-validation','protection')
$script:protectionTrusted = $true
$script:report = @{protection_restore_unconfirmed=$true;
    protection_input_off_unconfirmed=$false}
$script:calls = @()
function Invoke-ProtectionStep([string]$Name, [string[]]$ArgsOverride,
                               [switch]$Cleanup, [switch]$AllowDefaultRefusal) {
    $script:calls += $Name
    if ($Name -eq 'protection-default-hardware-power-restore-settings') {
        $script:restoreArgs = @($ArgsOverride)
    }
    if ($Name -eq 'protection-default-hardware-power-final') {
        return @{result=@{fixed_cc=[pscustomobject]@{range='low';current_a='0.20'};
            settings=[pscustomobject]@{hardware_power_limit=$Scenario};
            condition=@{raw=0;flags=@()};input_state='OFF'}}
    }
    return @{result=@{input_state='OFF'}}
}
$original = @{fixed_cc=[pscustomobject]@{range='low';current_a='0.20'};
    settings=[pscustomobject]@{hardware_power_limit=$Scenario}}
Restore-Protection 'protection-default-hardware-power' $original @('hardware_power_limit') $false
@{arguments=@($script:restoreArgs);calls=@($script:calls);
    confirmed=(-not $script:report.protection_restore_unconfirmed)} |
    ConvertTo-Json -Depth 5 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('original_limit', PROTECTION_ORIGINAL_LIMITS)
@pytest.mark.validation_safety
def test_protection_restores_original_hardware_power_max_via_named_default(protection_default_batch, original_limit):
    result = protection_default_batch[original_limit]
    assert result.returncode == 0, result.stdout + result.stderr
    output = json.loads(result.stdout.splitlines()[-1])
    expected = (["--restore-defaults", "hardware-power"] if original_limit == "260"
                else ["--hardware-power-limit", "250"])
    assert output["arguments"] == [
        "--hardware-validation", "protection", "--confirm", *expected,
    ]
    assert output["calls"] == [
        "protection-default-hardware-power-restore-guard",
        "protection-default-hardware-power-restore-settings",
        "protection-default-hardware-power-final",
    ]
    assert output["confirmed"] is True
