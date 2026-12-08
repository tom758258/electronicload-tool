"""Trigger validation, operator gates and restoration contracts."""
import json
from pathlib import Path
import re

import pytest

from ._support import (
    RESOURCE, _script_runner, assert_validation_average_plan, assert_validation_trigger_plan,
)


MANAGED_TRIGGER_SCENARIOS = [
    'success', 'snapshot_invalid', 'hold_mismatch', 'interval_mismatch', 'trace_timeout',
    'untrusted', 'feed_unconfirmed', 'off_unconfirmed', 'restore_mismatch',
    'transient_success', 'transient_failure',
]


@pytest.fixture(scope="module")
def managed_trigger_batch(tmp_path_factory):
    # Exercise the real selected-mode loop and shared restoration functions.
    # The controlled replies never open VISA or request a new operator confirmation.
    cases = MANAGED_TRIGGER_SCENARIOS
    results = _script_runner(tmp_path_factory.mktemp("managed_trigger_batch"))(
        [], batch=cases, harness="""
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $source, [ref]$null, [ref]$null)
$loop = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.ForStatementAst] -and
        $node.Extent.Text.StartsWith('for ($i = 1; $i -le $planned.Count; $i++)')
}, $true)
if ($null -eq $loop) { throw 'Selected-mode execution loop was not found.' }
$transient = $Scenario.StartsWith('transient_')
$planned = @(
    @{name='identify';command='identify';args=@()},
    @{name='input-state';command='input-state';args=@()},
    @{name='measure-off';command='measure';args=@()}
)
if ($transient) {
    $planned += @{name='transient-setup';command='set-transient-cc';args=@()}
} else {
    $planned += @(
        @{name='trace-trigger-hold';command='trigger-configure';
          args=@('--hardware-validation','trigger','--source','HOLD');execution='live';
          expected=@{source='HOLD';state_source='instrument_readback'}},
        @{name='trace-voltage-start';command='trace-start';args=@('--hardware-validation','trace');
          trace_expected=@{source='VOLT';points=10;interval='1'}}
    )
}
$planned += @{name='validation-average-restore';command='set-average';
    args=@('--hardware-validation','measurement-extensions','--count','2','--confirm');
    execution='live';average_end=$true}
$script:triggerPlans = @(
    @{name='trigger-snapshot';command='trigger-status';args=@('--hardware-validation','trigger')},
    @{name='trigger-restore';command='trigger-configure';
      args=@('--hardware-validation','trigger','--source','MANUAL','--interval-s','0.01')}
)
$script:report = @{status='NOT RUN';prechecks=@{input_off='NOT RUN'};
    trigger_restore_status='NOT RUN';trigger_input_off_unconfirmed=$false;
    trace_safe_shutdown_unconfirmed=$false;
    results=@(foreach ($step in ($planned[1..($planned.Count - 1)] + $script:triggerPlans)) {
        [ordered]@{name=$step.name;command=$step.command;arguments=$step.args;status='NOT RUN'}
    })}
$script:watch = [Diagnostics.Stopwatch]::StartNew()
$script:totalDeadlineMs = 900000
$script:perCommandDeadlineMs = 30000
$traceStartDeadlineMs = 120000
$script:triggerManaged = $true
$script:triggerSelected = $false
$script:traceSelected = -not $transient
$script:triggerTrusted = $true
$script:triggerOffConfirmed = $true
$script:triggerSourceMayHaveChanged = $false
$script:originalTriggerSnapshot = $null
$script:triggerTrials = @()
$script:triggerScope = @('--hardware-validation','trigger')
$script:traceCommunicationUntrusted = $false
$script:traceFeedStopUnconfirmed = $false
$script:expectedLibrary = 'fake-library'
$script:expectedManufacturer = 'fake-manufacturer'
$triggerCompleted = $false
$averageOriginal = 8
$averageChangeAttempted = $true
$inputOnAttempted = $false
$timerEnableAttempted = $false
$transientEnableAttempted = $false
$slowRiseEnableAttempted = $false
$readbackSelection = $null
$script:calls = @()
$script:restoreArgs = @()
function Read-Host { throw 'Unexpected extra operator confirmation.' }
function Invoke-LiveCommand([string]$Command, [string]$CaseName, [string[]]$ExtraArgs,
                            [int]$DeadlineMs, [int]$TerminationMs, [string]$ExpectedError,
                            [switch]$AllowCrHandoff, [switch]$Cleanup) {
    $script:calls += $CaseName
    $entry = $script:report.results | Where-Object { $_.name -ceq $CaseName }
    $entry.status = 'PASS'
    $payload = @{input_state='OFF';state_source='instrument_readback';
        visa=@{library='fake-library';manufacturer='fake-manufacturer'}}
    switch ($CaseName) {
        'trigger-snapshot' {
            $payload.source = if ($Scenario -ceq 'snapshot_invalid') { 'UNKNOWN' } else { 'EXTERNAL' }
            $payload.interval_s = '7.25'
        }
        'transient-setup' {
            if ($Scenario -ceq 'transient_failure') {
                Fail-Case $CaseName 'readback_mismatch' 'Synthetic Transient failure.'
            }
        }
        'trace-trigger-hold' {
            $payload.source = if ($Scenario -ceq 'hold_mismatch') { 'BUS' } else { 'HOLD' }
            $payload.interval_s = if ($Scenario -ceq 'interval_mismatch') { '1' } else { '7.25' }
        }
        'trace-voltage-start' {
            if ($Scenario -cin @('trace_timeout','untrusted','feed_unconfirmed','off_unconfirmed')) {
                if ($Scenario -ceq 'untrusted') {
                    $script:triggerTrusted = $false
                    $script:traceCommunicationUntrusted = $true
                }
                if ($Scenario -ceq 'feed_unconfirmed') {
                    $script:traceFeedStopUnconfirmed = $true
                    $script:report.trace_safe_shutdown_unconfirmed = $true
                }
                if ($Scenario -ceq 'off_unconfirmed') { $script:inputOnAttempted = $true }
                Fail-Case $CaseName 'trace_timeout' 'Synthetic TRACE failure.'
            }
            $payload.source = 'VOLT'
            $payload.points = 10
            $payload.interval_s = '1'
            $payload.sample_count = 10
            $payload.read_timestamp_utc_plus_8 = '2026-01-01T00:00:00+08:00'
            $payload.samples = @(1..10 | ForEach-Object { [pscustomobject]@{sample_index=$_;voltage_v=5.0} })
        }
        'trigger-restore' {
            if (-not $Cleanup) { throw 'Restore did not use the cleanup budget.' }
            $script:restoreArgs = $ExtraArgs
            $payload.source = if ($Scenario -ceq 'restore_mismatch') { 'HOLD' } else { 'EXTERNAL' }
            $payload.interval_s = '7.25'
        }
        'validation-average-restore' {
            $payload.average_count = 8
        }
    }
    if ($Command -in @('trigger-configure','trigger-status','trace-start','set-average')) {
        $payload.validation_only = $true
        $payload.validation_scope = $ExtraArgs[[Array]::IndexOf($ExtraArgs, '--hardware-validation') + 1]
    }
    return @{ok=$true;result=[pscustomobject]$payload}
}
$failure = $null
try { Invoke-Expression $loop.Extent.Text } catch {
    $failure = $_.Exception.Message
    $script:report.status = 'FAIL'
    Restore-TriggerAfterFailure
}
@{calls=$script:calls;restore_args=$script:restoreArgs;failure=$failure;
    restore_status=$script:report.trigger_restore_status;run_status=$script:report.status;
    cases=$script:report.results} | ConvertTo-Json -Depth 8 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario', MANAGED_TRIGGER_SCENARIOS)
@pytest.mark.validation_safety
def test_managed_trigger_lifecycle_uses_original_snapshot(managed_trigger_batch, scenario):
    result = managed_trigger_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    calls = evidence['calls']
    cases = {case['name']: case for case in evidence['cases']}
    if scenario == 'snapshot_invalid':
        assert calls[-1] == 'trigger-snapshot'
        assert cases['trigger-snapshot']['status'] == 'FAIL'
        assert evidence['restore_status'] == 'NOT RUN'
        assert evidence['failure'] and evidence['run_status'] == 'FAIL'
        return
    change = 'transient-setup' if scenario.startswith('transient_') else 'trace-trigger-hold'
    assert calls.index('trigger-snapshot') < calls.index(change)
    if scenario in ('hold_mismatch', 'interval_mismatch'):
        assert 'trace-voltage-start' not in calls
        assert cases['trace-trigger-hold']['status'] == 'FAIL'
    elif not scenario.startswith('transient_'):
        assert calls.index('trace-trigger-hold') < calls.index('trace-voltage-start')
    blocked = scenario in ('untrusted', 'feed_unconfirmed', 'off_unconfirmed')
    if blocked:
        assert 'trigger-restore' not in calls and 'cleanup-trigger-input-state' not in calls
        assert cases['trigger-restore']['status'] == 'NOT RUN'
        assert cases['trigger-restore']['manual_action_required'] is True
    else:
        assert calls.count('trigger-restore') == 1
        assert evidence['restore_args'] == [
            '--hardware-validation', 'trigger', '--source', 'EXTERNAL', '--interval-s', '7.25',
        ]
    assert evidence['restore_status'] == ('FAIL' if blocked or scenario == 'restore_mismatch' else 'PASS')
    if scenario in ('success', 'transient_success'):
        assert evidence['failure'] is None
        last_trial = 'transient-setup' if scenario == 'transient_success' else 'trace-voltage-start'
        assert calls.index(last_trial) < calls.index('trigger-restore') < calls.index('validation-average-restore')
    else:
        assert evidence['failure'] and evidence['run_status'] == 'FAIL'
        assert 'validation-average-restore' not in calls
        if not blocked and scenario != 'restore_mismatch':
            assert calls.index('cleanup-trigger-input-state') < calls.index('trigger-restore')


TRIGGER_BASELINE_SCENARIOS = ['success', 'trusted-failure', 'untrusted', 'restore-mismatch']


@pytest.fixture(scope="module")
def trigger_baseline_batch(tmp_path_factory):
    # Real batch orchestration and cleanup; no physical VISA or operator input.
    cases = TRIGGER_BASELINE_SCENARIOS
    results = _script_runner(tmp_path_factory.mktemp("trigger_baseline_batch"))(
        [], batch=cases, harness="""
$script:watch = @{ElapsedMilliseconds=0}
$script:totalDeadlineMs = 900000
$script:triggerTrusted = $true
$script:triggerOffConfirmed = $true
$script:triggerSelected = $true
$script:triggerFixedMayHaveChanged = $false
$script:triggerFixedOriginal = $null
$script:originalTriggerSnapshot = @{result=@{state_source='instrument_readback';validation_only=$true;
    validation_scope='trigger';input_state='OFF';source='EXTERNAL';interval_s='0.375'}}
$triggerScope = @('--hardware-validation','trigger')
$script:triggerPlans = @(@{name='trigger-restore';args=@()})
$script:triggerTrials = @(@{source='HOLD'},@{source='TIMER'},@{source='BUS'},@{source='EXTERNAL'})
$script:report = @{trigger_restore_status='NOT RUN';results=@(foreach ($name in
    @('trigger-snapshot','trigger-fixed-prepare','trigger-fixed-restore','trigger-restore')) {
    [ordered]@{name=$name;status='NOT RUN'}
})}
$script:calls = @()
function Read-Host { throw 'Unexpected operator confirmation.' }
function Save-Report {}
function Invoke-TriggerTrial($Trial) {
    $script:calls += $Trial.source
    if ($Trial.source -ceq 'TIMER' -and $Scenario -cne 'success' -and $Scenario -cne 'restore-mismatch') {
        if ($Scenario -ceq 'untrusted') { $script:triggerTrusted = $false; $script:triggerOffConfirmed = $false }
        throw 'Synthetic failed observation.'
    }
}
function Invoke-TriggerStep([string]$Name,[switch]$Cleanup,[string[]]$ArgsOverride) {
    $script:calls += $Name
    $entry = $script:report.results | Where-Object { $_.name -ceq $Name }
    $entry.status = 'PASS'
    $payload = @{input_state='OFF';validation_only=$true;validation_scope='trigger'}
    switch ($Name) {
        'trigger-fixed-prepare' {
            $script:triggerFixedOriginal = @{range='low';current_a='0.123';selector_a='0.2'}
            $script:triggerFixedMayHaveChanged = $true
            $payload.range='low'; $payload.current_a='0'; $payload.range_readback_a='0'
            $payload.original_fixed_cc=$script:triggerFixedOriginal
        }
        'trigger-fixed-restore' {
            if (-not $Cleanup -or -not $script:triggerTrusted -or -not $script:triggerOffConfirmed) {
                throw 'Unsafe restoration.'
            }
            $currentIndex = [Array]::IndexOf($ArgsOverride,'--current')
            $jsonIndex = [Array]::IndexOf($ArgsOverride,'--validation-settings-json')
            $restore = $ArgsOverride[$jsonIndex + 1] | ConvertFrom-Json
            if ($ArgsOverride[$currentIndex + 1] -cne '0.123' -or $restore.selector_a -cne '0.2') {
                throw 'Original restoration values were lost.'
            }
            $payload.range='low'; $payload.current_a='0.123'
            $payload.range_readback_a=if ($Scenario -ceq 'restore-mismatch') { '0.1' } else { '0.2' }
        }
        'trigger-restore' {
            if (-not $Cleanup) { throw 'Trigger restoration must use cleanup reserve.' }
            $payload.source='EXTERNAL'; $payload.interval_s='0.375'
        }
    }
    return @{result=$payload}
}
$failure = $null
try { Invoke-TriggerValidation } catch { $failure = $_.Exception.Message }
@{calls=$script:calls;failure=$failure;changed=$script:triggerFixedMayHaveChanged;
    cases=$script:report.results;source_restore=$script:report.trigger_restore_status} | ConvertTo-Json -Depth 10 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('scenario', TRIGGER_BASELINE_SCENARIOS)
@pytest.mark.validation_safety
def test_trigger_fixed_baseline_restores_only_with_confirmed_off(trigger_baseline_batch, scenario):
    result = trigger_baseline_batch[scenario]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    cases = {case['name']: case for case in evidence['cases']}
    assert evidence['calls'][:3] == ['trigger-fixed-prepare', 'HOLD', 'TIMER']
    if scenario == 'untrusted':
        assert evidence['calls'] == ['trigger-fixed-prepare', 'HOLD', 'TIMER']
        assert evidence['changed'] and evidence['failure']
        assert cases['trigger-fixed-restore']['manual_action_required']
        assert evidence['source_restore'] == 'FAIL'
    else:
        if scenario in ('success', 'restore-mismatch'):
            assert evidence['calls'][3:5] == ['BUS', 'EXTERNAL']
        assert evidence['calls'][-2:] == ['trigger-fixed-restore', 'trigger-restore']
        assert evidence['source_restore'] == 'PASS'
        assert bool(evidence['failure']) is (scenario != 'success')
        assert evidence['changed'] is (scenario == 'restore-mismatch')
        if scenario == 'restore-mismatch':
            assert cases['trigger-fixed-restore']['status'] == 'FAIL'


def test_trigger_validation_script_plan_and_noninteractive_refusal(run_script):
    plan = run_script(['-Modes', 'trigger'])
    assert plan.returncode == 2, plan.stdout + plan.stderr
    assert 'requires an interactive console' in plan.stdout
    report_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', plan.stdout)[-1])
    text = report_path.read_text(encoding='utf-8-sig')
    report = json.loads(text)
    assert report['overall_status'] == 'BLOCKED' and report['hardware_touched'] is False
    assert report['prechecks']['plan'] == 'PASS'
    assert report['trigger_restore_status'] == 'NOT RUN'
    assert RESOURCE not in text and not (report_path.parents[1] / 'private').exists()
    cases = {entry['name']: entry for entry in report['cases']}
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    assert report['trigger_observation_seconds'] == 15
    assert report['trigger_max_on_seconds'] == 60
    assert_validation_average_plan(cases, True)
    assert_validation_trigger_plan(cases, ['trigger'])
    assert not any(name.startswith('trigger-manual-') for name in cases)
    for source in ('hold', 'timer', 'bus', 'external'):
        assert cases[f'trigger-{source}-configure']['command'] == 'trigger-configure'
        assert cases[f'trigger-{source}-source-status']['command'] == 'trigger-status'
        assert '--confirm' in cases[f'trigger-{source}-on']['arguments']
        assert cases[f'trigger-{source}-off']['command'] == 'input-off'
        software = source in ('hold', 'bus')
        assert cases[f'trigger-{source}-observed']['command'] == ('automatic-observation' if software else 'trigger-observe')
        assert (f'trigger-{source}-dispatch' in cases) == software
        capture = cases[f'trigger-{source}-dispatch' if software else f'trigger-{source}-observed']
        assert capture['command'] == 'trigger-observe'
        names = list(cases)
        capture_name = f'trigger-{source}-dispatch' if software else f'trigger-{source}-observed'
        assert names.index(f'trigger-{source}-on') < names.index(capture_name) < names.index(f'trigger-{source}-off')
        assert 'MEAS:CURR?' in capture['queries']
        assert ('STAT:QUES:COND?' in capture['queries']) == (source in ('hold', 'bus', 'external'))
        assert capture['planned_writes'] == (
            ['SYST:REM', 'TRIG:IMM' if source == 'hold' else '*TRG'] if software else [])
    assert cases['trigger-bus-setup']['command'] == 'set-list-cc'
    for source in ('bus', 'external'):
        assert cases[f'trigger-{source}-readback']['command'] == 'list-status'
        assert list(cases).index(f'trigger-{source}-readback') < list(cases).index(f'trigger-{source}-on')
    assert cases['trigger-hold-setup']['command'] == 'set-transient-cc'
    pulse_args = cases['trigger-hold-setup']['arguments']
    assert pulse_args[pulse_args.index('--pulse-width') + 1] == '2'
    timer_args = cases['trigger-timer-configure']['arguments']
    assert timer_args[timer_args.index('--interval-s') + 1] == '5'
    list_args = cases['trigger-bus-setup']['arguments']
    list_plan = json.loads(list_args[list_args.index('--arguments-json') + 1])
    assert list_plan['repeat_count'] == 1
    assert [step['width_s'] for step in list_plan['steps']] == [2, 2]
    assert not any(name.startswith('transient-') or name.startswith('cc-') for name in cases)
    for flags in (['-PulseWidth', '0.001'],
                  ['-TriggerObservationSeconds', '40', '-TriggerListWidthA', '20', '-TriggerListWidthB', '20']):
        refused_plan = run_script(['-Modes', 'trigger', '-PlanOnly', *flags])
        assert refused_plan.returncode == 2, refused_plan.stdout + refused_plan.stderr
    mixed = run_script(['-Modes', 'transient-cc,trace,trigger', '-PlanOnly'])
    assert mixed.returncode == 0, mixed.stdout + mixed.stderr
    mixed_report_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', mixed.stdout)[-1])
    mixed_cases = {case['name']: case for case in json.loads(
        mixed_report_path.read_text(encoding='utf-8-sig'))['cases']}
    assert_validation_trigger_plan(mixed_cases, ['transient-cc', 'trace', 'trigger'])
    mixed_names = list(mixed_cases)
    assert mixed_names.index('trigger-snapshot') < mixed_names.index('transient-continuous-auto-setup')
    assert mixed_names.index('trace-powered-final-state') < mixed_names.index('trigger-hold-configure')


EXTERNAL_TRIGGER_READY = [True, False]


@pytest.fixture(scope="module")
def external_trigger_batch(tmp_path_factory):
    # Exercise the actual trial with scripted instrument replies and clock.
    cases = EXTERNAL_TRIGGER_READY
    results = _script_runner(tmp_path_factory.mktemp("external_trigger_batch"))(
        [], batch=['ready' if ready else 'cancel' for ready in cases], harness="""
$script:watch = @{ElapsedMilliseconds=0}
$script:totalDeadlineMs = 900000
$script:perCommandDeadlineMs = 30000
$TriggerMaxOnSeconds = 60
$TriggerObservationSeconds = 15
$TriggerListRepeat = 1
$LevelA = '0.1'; $LevelB = '0.2'
$RiseSlew = '0.1'; $FallSlew = '0.1'
$TriggerListWidthA = '2'; $TriggerListWidthB = '2'
$TriggerExternalSetup = 'reviewed fixture'
$script:triggerTrusted = $true
$script:triggerProcessStillRunning = $false
$script:triggerArtifacts = @()
$script:report = @{results=@(foreach ($suffix in @('setup','observed','off','release')) {
    [ordered]@{name="trigger-external-$suffix";status='NOT RUN'}
})}
$script:calls = @()
function Read-ValidationAnswer([string]$Prompt, [string]$CaseName, [switch]$DiscardPendingKeys) {
    if (-not $DiscardPendingKeys -or $CaseName -cne 'trigger-external-observed' -or
        -not $script:triggerOffConfirmed) { throw 'Unsafe EXTERNAL readiness confirmation.' }
    $script:calls += 'equipment-confirmation'
    if ($Scenario -ceq 'ready') { return '' }
    return 'cancel'
}
function Read-Host { throw 'EXTERNAL must use the bounded readiness confirmation.' }
function Start-Sleep([int]$Milliseconds) { $script:watch.ElapsedMilliseconds += $Milliseconds }
function Save-Report {}
function Get-TimerMonotonicNs { return [long]$script:watch.ElapsedMilliseconds * 1000000L }
function Invoke-TriggerStep([string]$Name, [int]$DeadlineMs, [int]$TerminationMs,
                            [long]$ObservationDeadlineNs, [switch]$Cleanup) {
    $script:calls += $Name
    switch ($Name) {
        'trigger-external-source-status' { return @{result=@{input_state='OFF';source='EXTERNAL'}} }
        'trigger-external-readback' {
            return @{result=@{state_source='instrument_readback';selected=$true;input_state='OFF';
                configuration=@{range='low';repeat_count=1;step_count=2;steps=@(
                    @{current_a=0.1;slew_a_per_us=0.1;width_s=2},
                    @{current_a=0.2;slew_a_per_us=0.1;width_s=2}
                )}}}
        }
        'trigger-external-on' { return @{result=@{input_state='ON'}} }
        'trigger-external-observed' {
            Write-Host 'External capture ready (synthetic evidence)'
            return @{result=@{validation_only=$true;validation_scope='trigger';trigger_source='EXTERNAL';
                waveform_completion_known=$true;observation=@{source='instrument_current_samples';
                    sample_count=10;events_confirmed=1;list_run_completed=$true}}}
        }
        default { return @{result=@{input_state='OFF'}} }
    }
}
try {
    Invoke-TriggerTrial @{prefix='trigger-external';source='EXTERNAL';isList=$true}
} catch {
    $entry = $script:report.results | Where-Object { $_.name -ceq 'trigger-external-observed' }
    if ($Scenario -cne 'cancel' -or $entry.error_code -cne 'operator_cancelled') { throw }
}
$entry = $script:report.results | Where-Object { $_.name -ceq 'trigger-external-observed' }
@{calls=$script:calls;status=$entry.status;error_code=$entry.error_code;
    off_confirmed=$script:triggerOffConfirmed} | ConvertTo-Json -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('ready', EXTERNAL_TRIGGER_READY)
@pytest.mark.validation_safety
def test_external_trigger_confirms_equipment_before_input_on(external_trigger_batch, ready):
    result = external_trigger_batch[ready]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    assert evidence['off_confirmed']
    expected = [f'trigger-external-{suffix}' for suffix in ('configure', 'source-status', 'setup', 'readback')]
    expected.append('equipment-confirmation')
    if ready:
        assert evidence['status'] == 'PASS'
        expected.extend(f'trigger-external-{suffix}' for suffix in ('on', 'observed', 'off'))
    else:
        assert evidence['status'] == 'FAIL' and evidence['error_code'] == 'operator_cancelled'
    expected.append('trigger-external-release')
    assert evidence['calls'] == expected
    assert 'capture-ready message' in result.stdout


TRIGGER_FAILURE_SOURCES = ['HOLD', 'BUS']
TRIGGER_FAILURE_SCENARIOS = ['baseline', 'uncertain-write', 'waveform', 'identity', 'unknown']


@pytest.fixture(scope="module")
def trigger_failure_batch(tmp_path_factory):
    # Real trial and cleanup; only CLI exchanges and clock are fake.
    cases = [(source, scenario) for scenario in TRIGGER_FAILURE_SCENARIOS for source in TRIGGER_FAILURE_SOURCES]
    results = _script_runner(tmp_path_factory.mktemp("trigger_failure_batch"))(
        [], batch=[f'{source}:{scenario}' for source, scenario in cases], harness="""
$source, $fault = $Scenario.Split(':')
$prefix = "trigger-$($source.ToLowerInvariant())"
$script:watch = @{ElapsedMilliseconds=0}
$script:totalDeadlineMs = 900000
$script:perCommandDeadlineMs = 30000
$TriggerMaxOnSeconds = 60
$TriggerObservationSeconds = 15
$TriggerListRepeat = 1
$LevelA = '0.1'; $LevelB = '0.2'
$RiseSlew = '0.1'; $FallSlew = '0.1'
$TriggerListWidthA = '2'; $TriggerListWidthB = '2'
$script:triggerTrusted = $true
$script:triggerProcessStillRunning = $false
$script:triggerArtifacts = @()
$script:report = @{results=@(foreach ($suffix in @('setup','dispatch','observed','off','release')) {
    [ordered]@{name="$prefix-$suffix";status='NOT RUN'}
})}
$script:calls = @()
function Start-Sleep([int]$Milliseconds) { $script:watch.ElapsedMilliseconds += $Milliseconds }
function Save-Report {}
function Get-TimerMonotonicNs { return [long]$script:watch.ElapsedMilliseconds * 1000000L }
function Invoke-TriggerStep([string]$Name, [int]$DeadlineMs, [int]$TerminationMs,
                            [long]$ObservationDeadlineNs, [switch]$Cleanup) {
    $script:calls += $Name
    switch ($Name) {
        "$prefix-source-status" { return @{result=@{input_state='OFF';source=$source}} }
        "$prefix-readback" {
            return @{result=@{state_source='instrument_readback';selected=$true;input_state='OFF';
                configuration=@{range='low';repeat_count=1;step_count=2;steps=@(
                    @{current_a=0.1;slew_a_per_us=0.1;width_s=2},
                    @{current_a=0.2;slew_a_per_us=0.1;width_s=2}
                )}}}
        }
        "$prefix-on" { return @{result=@{input_state='ON'}} }
        "$prefix-dispatch" {
            $dispatch = $script:report.results | Where-Object { $_.name -ceq $Name }
            if ($fault -cne 'unknown') {
                $dispatch['error_diagnostics'] = [ordered]@{
                    software_trigger_write_attempted=($fault -cnotin @('baseline','identity'))
                    software_trigger_write_confirmed=($fault -ceq 'waveform')
                }
            }
            $code = 'trigger_observation_unconfirmed'
            if ($fault -ceq 'uncertain-write') { $script:triggerTrusted = $false; $code = 'write_failed' }
            if ($fault -ceq 'identity') { $script:triggerTrusted = $false; $code = 'identity_mismatch' }
            if ($fault -ceq 'unknown') { $script:triggerTrusted = $false; $code = 'deadline_expired' }
            Fail-Case $Name $code 'Synthetic capture failure.'
        }
        default { return @{result=@{input_state='OFF'}} }
    }
}
try {
    Invoke-TriggerTrial @{prefix=$prefix;source=$source;isList=($source -ceq 'BUS')}
    throw 'Expected capture failure.'
} catch {
    if ($_.Exception.Message -cne 'Synthetic capture failure.') { throw }
}
@{cases=$script:report.results;calls=$script:calls;off_confirmed=$script:triggerOffConfirmed} | ConvertTo-Json -Depth 8 -Compress
""")
    return dict(zip(cases, results, strict=True))


@pytest.mark.parametrize('source', TRIGGER_FAILURE_SOURCES)
@pytest.mark.parametrize('scenario', TRIGGER_FAILURE_SCENARIOS)
@pytest.mark.validation_safety
def test_software_trigger_failure_attribution(trigger_failure_batch, source, scenario):
    result = trigger_failure_batch[(source, scenario)]
    assert result.returncode == 0, result.stdout + result.stderr
    evidence = json.loads(result.stdout.splitlines()[-1])
    prefix = f'trigger-{source.lower()}'
    cases = {case['name']: case for case in evidence['cases']}
    dispatch, observed = cases[f'{prefix}-dispatch'], cases[f'{prefix}-observed']
    if scenario in {'waveform', 'baseline', 'identity'}:
        assert dispatch['status'] == ('PASS' if scenario == 'waveform' else 'NOT RUN')
        assert dispatch['trigger_dispatch_exchange'] == ('CONFIRMED' if scenario == 'waveform' else 'NOT ATTEMPTED')
        assert 'error_code' not in dispatch
        assert observed['status'] == 'FAIL'
        assert observed['error_code'] == ('identity_mismatch' if scenario == 'identity' else 'trigger_observation_unconfirmed')
        assert observed['error_diagnostics']['software_trigger_write_confirmed'] is (scenario == 'waveform')
    else:
        assert dispatch['status'] == 'FAIL'
        assert dispatch['trigger_dispatch_exchange'] == ('UNKNOWN' if scenario == 'unknown' else 'UNCONFIRMED')
        assert observed['status'] == 'NOT RUN' and observed['error_code'] == 'observation_blocked_by_dispatch'
    if scenario in {'uncertain-write', 'identity', 'unknown'}:
        assert not evidence['off_confirmed']
        assert f'{prefix}-off' not in evidence['calls'] and f'{prefix}-release' not in evidence['calls']
    else:
        assert evidence['off_confirmed']
        assert evidence['calls'][-2:] == [f'{prefix}-off', f'{prefix}-release']
