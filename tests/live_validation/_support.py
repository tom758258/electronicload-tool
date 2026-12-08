"""Shared helpers for offline PowerShell validation tests."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
RESOURCE = 'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR'
ASRL = 'ASRL999::INSTR'
FULL_MODES = [
    'cc', 'cv', 'cr', 'cw', 'transient-cc', 'transient-cv', 'transient-cr', 'transient-cw',
    'trace', 'cr-led', 'current-slow-rise', 'trigger', 'input-timer', 'protection',
    'system-query', 'readback', 'sequence', 'workflow', 'measurement-extensions',
    'auxiliary-controls', 'list-cc',
]


def _script_runner(tmp_path):
    powershell = shutil.which('pwsh')
    if os.name == 'nt' and os.environ.get('GITHUB_ACTIONS') == 'true':
        if powershell is None:
            pytest.fail('PowerShell 7 (pwsh) is required in the Windows validation jobs.')
        if shutil.which('powershell.exe') is None:
            pytest.fail('Windows PowerShell (powershell.exe) is required in the Windows validation jobs.')
    powershell = powershell or shutil.which('powershell')
    if powershell is None:
        local = ROOT / '.tmp_tests/powershell/pwsh'
        if not local.is_file():
            if os.environ.get('GITHUB_ACTIONS') == 'true':
                pytest.fail('PowerShell is required in the Windows validation jobs.')
            pytest.skip('PowerShell is required for the script check.')
        powershell = str(local)
    (tmp_path / 'sitecustomize.py').write_text(
        'import pyvisa\n'
        'from pathlib import Path\n'
        'def forbidden(*args, **kwargs):\n'
        f'    Path({str(tmp_path / "visa-attempt")!r}).touch()\n'
        '    raise AssertionError("Physical VISA forbidden in script tests")\n'
        'pyvisa.ResourceManager = forbidden\n'
        'pyvisa.highlevel.open_visa_library = forbidden\n', encoding='utf-8')
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(tmp_path), str(ROOT))))
    for name in ('XDG_CACHE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME'):
        directory = tmp_path / name.lower()
        directory.mkdir()
        env[name] = str(directory)
    def run(extra, *, source_limits=False, mode_array=None, preflight=False, resource=RESOURCE,
            harness=None, extra_env=None, windows_powershell=False, batch=None):
        engine = powershell
        policy = []
        if windows_powershell and os.name == 'nt':
            engine = shutil.which('powershell.exe')
            assert engine is not None, 'Windows PowerShell is required for default preflight.'
            policy = ['-ExecutionPolicy', 'Bypass']
        script = ROOT / 'scripts/live-cli-check.ps1'
        if harness is None:
            args = ([str(ROOT / 'scripts/preflight-cli.ps1')] if preflight else
                    [str(script), '-Target', 'itech-it8812c'])
            if resource is not None and not preflight:
                args += ['-Resource', resource]
            if source_limits and not preflight:
                args += ['-SourceCurrentLimitA', '0.5', '-SourceVoltageLimitV', '12']
        else:
            # Run the real function bodies against controlled responses, without an interactive
            # console or any of the script's hardware-dispatch code.
            harness_path = tmp_path / 'harness.ps1'
            harness_path.write_text(
                "param([string]$Scenario)\n$ErrorActionPreference = 'Stop'\n"
                f"$source = '{str(script).replace(chr(39), chr(39) * 2)}'\n"
                "$ast = [System.Management.Automation.Language.Parser]::ParseFile("
                "$source, [ref]$null, [ref]$null)\n"
                "foreach ($node in $ast.EndBlock.Statements) {\n"
                "    if ($node.Name -in @('Invoke-ProtectionValidation','Invoke-ProtectionStep',"
                "'Get-ProtectionWriteProgress','Assert-InputOff',"
                "'Assert-ReadbackFields','Fail-Case','Invoke-TimerExpiry','Invoke-LiveCommand','Get-WorkflowFailureEvidence',"
                "'Get-SettingsFailureEvidence',"
                "'Get-TimerMonotonicNs','Get-TimerRemainingMs','Get-TimerObservationDeadlineNs',"
                "'Confirm-TimerExpiry','Confirm-WorkflowLoad','Confirm-WorkflowMeasurement','Assert-Runtime','Save-Report',"
                "'New-CliProcessInfo','New-LiveCliProcess','Invoke-SelectedPreflight',"
                "'Test-SourceConnectedTrials','Confirm-OperatorStart','Confirm-IsolatedBatch',"
                "'Confirm-ProtectionOperator','Invoke-PoweredProtectionTrial','Restore-Protection',"
                "'Get-ProtectionSetArgs','Invoke-TriggerTrial','Assert-TriggerOff',"
                "'Invoke-TriggerStep','Assert-TriggerSnapshot','Test-TriggerRestoreSafe',"
                "'Invoke-TriggerValidation','Restore-TriggerFixedCc','Restore-TriggerAfterFailure','Assert-TraceResult')) {\n"
                "        Invoke-Expression $node.Extent.Text\n"
                "    }\n}\n" + harness, encoding='utf-8')
            args = [str(harness_path)]
        if batch is not None:
            # Pure fake-response harnesses only. Each invocation of the file
            # creates a fresh script scope; no live entry point, real timing
            # subprocess or mutable scenario state is shared.
            assert harness is not None and not extra and mode_array is None and not extra_env
            assert len(set(batch)) == len(batch)
            batch_path = tmp_path / "batch.ps1"
            quoted = str(harness_path).replace("'", "''")
            batch_path.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                "$results = @(foreach ($case in (ConvertFrom-Json $env:VALIDATION_TEST_BATCH)) {\n"
                "    try {\n"
                f"        $output = @(& '{quoted}' -Scenario ([string]$case) *>&1)\n"
                "        @{scenario=[string]$case;code=0;stdout=($output -join \"`n\");stderr=''}\n"
                "    } catch { @{scenario=[string]$case;code=1;stdout='';stderr=$_.ToString()} }\n"
                "})\n"
                "ConvertTo-Json -InputObject $results -Depth 4 -Compress\n",
                encoding="utf-8",
            )
            args = [str(batch_path)]
            extra_env = {"VALIDATION_TEST_BATCH": json.dumps(batch)}
        args += extra
        if mode_array is None:
            invocation = ['-File', *args]
        else:
            # Exercise native PowerShell array syntax as well as external -File comma lists.
            quoted = ["'" + arg.replace("'", "''") + "'" if not arg.startswith('-') else arg
                      for arg in args]
            invocation = ['-Command', '& ' + ' '.join(quoted) + ' -Modes ' + mode_array]
        result = subprocess.run(
            [engine, '-NoProfile', '-NonInteractive', *policy, *invocation], cwd=ROOT,
            env={**env, **(extra_env or {})},
            stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=180)
        assert not (tmp_path / 'visa-attempt').exists(), result.stdout + result.stderr
        if batch is not None:
            assert result.returncode == 0, result.stdout + result.stderr
            outcomes = json.loads(result.stdout)
            assert [item['scenario'] for item in outcomes] == batch
            return [subprocess.CompletedProcess([scenario], item["code"], item["stdout"], item["stderr"])
                    for scenario, item in zip(batch, outcomes, strict=True)]
        return result

    return run


def assert_validation_average_plan(cases, connected, extensions=False):
    original, baseline, restore = ('validation-average-original', 'validation-average-baseline',
                                   'validation-average-restore')
    names = list(cases)
    if not connected:
        assert {original, baseline, restore}.isdisjoint(cases)
        return
    assert names.index('measure-off') < names.index(original) < names.index(baseline)
    assert cases[original]['command'] == 'average-status'
    assert cases[original]['arguments'] == ['--hardware-validation', 'readback']
    assert cases[baseline]['command'] == 'set-average'
    assert cases[baseline]['arguments'] == [
        '--hardware-validation', 'measurement-extensions', '--count', '2', '--confirm',
    ]
    assert cases[baseline]['planned_writes'] == ['SYST:REM', 'SENS:AVER:COUN 2']
    assert 'SENS:AVER:COUN?' in cases[baseline]['queries']
    final = 'measurement-extensions-average' if extensions else restore
    assert names.index(baseline) < names.index(final)
    if extensions:
        assert restore not in cases
        assert cases[final]['planned_writes'] == ['SYST:REM', 'SENS:AVER:COUN 8']
    else:
        assert cases[final]['arguments'][-2:] == ['<original>', '--confirm']
        assert cases[final]['planned_writes'] == ['SYST:REM', 'SENS:AVER:COUN <original>']
    for case in cases.values():
        if case['command'] in ('input-on', 'cc-timed-load', 'cc-discharge', 'sequence',
                               'trigger-observe', 'protection-trial'):
            assert names.index(baseline) < names.index(case['name']) < names.index(final)


def assert_validation_trigger_plan(cases, modes):
    managed = 'trace' in modes or 'trigger' in modes or any(m.startswith('transient-') for m in modes)
    names = list(cases)
    assert ('trigger-snapshot' in cases) is managed
    assert ('trigger-restore' in cases) is managed
    assert ('trace-trigger-hold' in cases) is ('trace' in modes)
    assert ('trigger-fixed-prepare' in cases) is ('trigger' in modes)
    assert ('trigger-fixed-restore' in cases) is ('trigger' in modes)
    if 'trigger' in modes:
        prepare, restore = cases['trigger-fixed-prepare'], cases['trigger-fixed-restore']
        assert prepare['command'] == restore['command'] == 'set-cc'
        assert prepare['planned_writes'] == ['SYST:REM', 'CURR 0', 'CURR:RANG 0']
        assert 'RES:LED:STAT?' in prepare['queries']
        assert any(item['writes'] == ['RES:LED:STAT 0'] for item in prepare['conditional_writes'])
        assert restore['planned_writes'] == ['SYST:REM', 'CURR 0', 'CURR:RANG <original>']
        assert '<original>' in restore['arguments']
        assert names.index('trigger-fixed-prepare') < names.index('trigger-hold-configure')
        assert names.index('trigger-external-release') < names.index('trigger-fixed-restore') < names.index('trigger-restore')
        for suffix in ('enable', 'on', 'dispatch'):
            args = cases[f'trigger-hold-{suffix}']['arguments']
            settings = args[args.index('--validation-settings-json') + 1]
            if isinstance(settings, str):
                settings = json.loads(settings)
            assert settings['fixed_cc_baseline_a'] == 0
    if not managed:
        return
    assert cases['trigger-snapshot']['command'] == 'trigger-status'
    assert cases['trigger-restore']['command'] == 'trigger-configure'
    assert names.index('measure-off') < names.index('trigger-snapshot')
    assert names.index('trigger-restore') < names.index(
        'measurement-extensions-average' if 'measurement-extensions' in modes else 'validation-average-restore')
    for case in cases.values():
        if case['command'] in ('set-transient-cc', 'set-transient-cv', 'set-transient-cr', 'set-transient-cw'):
            assert names.index('trigger-snapshot') < names.index(case['name']) < names.index('trigger-restore')
    if 'trace' in modes:
        hold = cases['trace-trigger-hold']
        assert hold['command'] == 'trigger-configure'
        assert hold['arguments'] == ['--hardware-validation', 'trigger', '--source', 'HOLD']
        assert hold['planned_writes'] == ['SYST:REM', 'TRIG:SOUR HOLD']
        assert names.index('trigger-snapshot') < names.index('trace-trigger-hold') < names.index('trace-voltage-configure')
        assert names.index('trace-powered-final-state') < names.index('trigger-restore')
    if 'trigger' not in modes:
        assert not any(name.startswith(('trigger-hold-', 'trigger-timer-', 'trigger-bus-', 'trigger-external-'))
                       for name in names)


def assert_report(result, expected, modes):
    assert result.returncode == (0 if expected == 'PLAN ONLY' else 2), result.stdout + result.stderr
    paths = re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)
    assert paths, result.stdout + result.stderr
    report_text = Path(paths[-1]).read_text(encoding='utf-8-sig')
    report = json.loads(report_text)
    assert report['overall_status'] == expected
    assert report['hardware_touched'] is False
    assert report['prechecks']['plan'] == 'PASS'
    assert report['summary_counts']['passed'] == report['summary_counts']['skipped'] == 0
    assert report['summary_counts']['failed'] == 0
    assert RESOURCE not in report_text
    assert not (Path(paths[-1]).parents[1] / 'private').exists()
    cases = {case['name']: case for case in report['cases']}
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    expected_names = ['input-state', 'measure-off']
    assert_validation_trigger_plan(cases, modes)
    managed = any(mode.startswith('transient-') for mode in modes)
    if managed:
        expected_names += ['trigger-snapshot']
    connected = any(mode in ('cc', 'cv', 'cr', 'cw') or mode.startswith('transient-') for mode in modes)
    assert_validation_average_plan(cases, connected)
    if connected:
        expected_names += ['validation-average-original', 'validation-average-baseline']
    if 'cc' in modes:
        expected_names += ['set-cc-high', 'cc-handoff-from-cr', 'set-cc-high-readback',
                           'set-cc-auto', 'set-cc-low', 'set-cc-low-readback', 'input-on',
                           'measure-on', 'input-off', 'final-input-state']
        assert cases['set-cc-high']['arguments'][-1] == 'high'
        assert cases['cc-handoff-from-cr']['arguments'] == [
            *cases['set-cc-high']['arguments'], '--hardware-validation', 'cr-led',
        ]
        assert cases['cc-handoff-from-cr']['condition']
        assert cases['set-cc-low']['arguments'][-1] == 'low'
        assert cases['set-cc-auto']['arguments'][-1] == 'auto'
        assert cases['set-cc-auto']['expected_range'] == 'low'
    prefixes = {
        'cv': ('cv-low', 'cv-high'), 'cr': ('cr-low', 'cr-high'), 'cw': ('cw',),
        'transient-cc': ('transient-continuous-auto', 'transient-pulse-low',
                         'transient-toggle-high', 'transient-continuous-high',
                         'transient-pulse-auto-high'),
        **{f'transient-{f}': tuple(f'transient-{f}-{m}' for m in ('continuous', 'pulse', 'toggle'))
           for f in ('cv', 'cr', 'cw')},
    }
    for mode, trials in prefixes.items():
        if mode not in modes:
            continue
        steps = ['setup', 'readback', 'on', 'measure', 'off', 'final-state']
        if mode.startswith('transient-'):
            steps = ['setup', 'enable', 'on', 'trigger-1', 'trigger-2', 'status-on',
                     'measure', 'off', 'disable', 'status-off', 'final-state']
        for prefix in trials:
            if prefix in ('cv-low', 'cr-low', 'cr-high'):
                automatic = 'cv-auto' if mode == 'cv' else prefix.replace('cr-', 'cr-auto-')
                expected_names += [f'{automatic}-setup']
                setup = cases[f'{automatic}-setup']
                assert setup['command'] == f'set-{mode}'
                assert setup['arguments'][setup['arguments'].index('--range') + 1] == 'auto'
                expected_range = 'high' if prefix == 'cr-high' else 'low'
                assert setup['expected_range'] == expected_range
            expected_names += [f'{prefix}-{step}' for step in steps]
            assert cases[f'{prefix}-setup']['command'] == f'set-{mode}'
            assert cases[f'{prefix}-off']['command'] == 'input-off'
            assert cases[f'{prefix}-final-state']['command'] == 'input-state'
            if mode.startswith('transient-'):
                for step in ('trigger-1', 'trigger-2'):
                    assert cases[f'{prefix}-{step}']['command'] == 'transient-trigger'
                assert cases[f'{prefix}-disable']['command'] == 'transient-disable'
                assert cases[f'{prefix}-status-off']['arguments'] == ['--hardware-validation', 'readback']
            else:
                assert cases[f'{prefix}-readback']['command'] == 'fixed-status'
    if 'cr-led' in modes:
        expected_names += ['cr-led-set', 'cr-led-status-on', 'cr-led-plain-cr', 'cr-led-status-off',
                           'cr-led-set-again', 'cr-led-leave-for-cc', 'cr-led-status-after-cc',
                           'cr-led-final-input-state']
        assert cases['cr-led-set']['expected_range'] == cases['cr-led-plain-cr']['expected_range'] == 'high'
        assert cases['cr-led-leave-for-cc']['arguments'][-2:] == ['--hardware-validation', 'cr-led']
    if 'current-slow-rise' in modes:
        expected_names += ['slow-rise-set-cc', 'slow-rise-enable', 'slow-rise-explicit-input-off',
                           'slow-rise-status-after-off', 'slow-rise-repeat-cc', 'slow-rise-status-after-cc',
                           'slow-rise-block-cv', 'slow-rise-disable', 'slow-rise-status-disabled',
                           'slow-rise-final-input-state', 'cleanup-slow-rise-input-state',
                           'cleanup-slow-rise-disable', 'cleanup-slow-rise-status']
        assert cases['slow-rise-explicit-input-off']['command'] == 'input-off'
        assert cases['slow-rise-disable']['arguments'] == ['--hardware-validation', 'current-slow-rise']
        assert cases['cleanup-slow-rise-disable']['arguments'] == cases['slow-rise-disable']['arguments']
        assert all(cases[name]['condition'] for name in expected_names[-3:])
        refusal = cases['slow-rise-block-cv']
        assert refusal['command'] == 'set-cv'
        assert refusal['arguments'][-2:] == ['--hardware-validation', 'cv']
        assert refusal['expected_error'] == 'current_slow_rise_enabled'
    if managed:
        expected_names += ['trigger-restore']
    if connected:
        expected_names += ['validation-average-restore']
    assert list(cases) == expected_names
    assert report['summary_counts']['total'] == report['summary_counts']['not_run'] == len(expected_names)
    assert len(report['cases']) == len(expected_names)  # No duplicate selected trials.
    for case in cases.values():
        if case['command'] == 'input-on':
            assert '--confirm' in case['arguments']
    has_validation_modes = any(mode != 'cc' for mode in modes)
    assert report['includes_validation_modes'] is has_validation_modes
    assert report['per_command_deadline_ms'] == 30000
    assert report['total_deadline_ms'] == (900000 if has_validation_modes else 240000)
    summary = Path(paths[-1]).with_name('summary.md').read_text(encoding='utf-8-sig')
    assert RESOURCE not in summary
    assert f"Git HEAD: {report['git_head'] or 'N/A'}" in summary
    assert f"Package version: {report['package_version'] or 'N/A'}" in summary
    for name in expected_names:
        assert f'{name}: NOT RUN' in summary
    return report


def assert_selected_modes_plan(result, mode, connection, resource, plan_only, slot=1):
    assert result.returncode == (0 if plan_only else 2), result.stdout + result.stderr
    path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
    report_text = path.read_text(encoding='utf-8-sig')
    report = json.loads(report_text)
    summary = path.with_name('summary.md').read_text(encoding='utf-8-sig')
    assert resource not in report_text + summary + result.stdout and str(ROOT) not in report_text
    assert not (path.parents[1] / 'private').exists()
    assert report['overall_status'] == ('PLAN ONLY' if plan_only else 'BLOCKED')
    assert report['validation_mode'] == ('plan-only' if plan_only else 'live')
    assert not report['hardware_touched'] and report['resource'] == '<redacted>'
    assert report['prechecks']['plan'] == 'PASS'
    assert report['prechecks']['preflight'] == 'NOT RUN'
    assert report['connection'] == connection
    cases = {case['name']: case for case in report['cases']}
    selected = FULL_MODES if mode == 'full' else [name for name in FULL_MODES if name in mode.split(',')]
    assert report['modes'] == selected
    connected = any(name in ('cc', 'cv', 'cr', 'cw', 'trace', 'trigger', 'input-timer', 'protection',
                             'sequence', 'workflow') or name.startswith('transient-') for name in selected)
    assert_validation_average_plan(cases, connected, 'measurement-extensions' in selected)
    assert_validation_trigger_plan(cases, selected)
    assert len(cases) == len(report['cases'])
    assert report['summary_counts'] == {
        'total': len(cases), 'passed': 0, 'failed': 0, 'skipped': 0, 'not_run': len(cases),
    }
    expected_extensions = {
        'workflow': ('workflow-measure-log', 'workflow-measure-until',
                     'workflow-cc-timed-load', 'workflow-cc-discharge',
                     'workflow-measure-log-automatic', 'workflow-measure-until-automatic',
                     'workflow-measure-log-maintain-on', 'workflow-measure-until-maintain-on'),
        'measurement-extensions': ('measurement-extensions-min-max', 'measurement-extensions-discharge',
                                   'measurement-extensions-average'),
        'auxiliary-controls': ('auxiliary-controls-von', 'auxiliary-controls-short', 'auxiliary-controls-slew'),
        'list-cc': ('list-cc-settings',),
        'readback': ('fixed-status-cc', 'fixed-status-cv', 'fixed-status-cr', 'fixed-status-cw',
                     'transient-status', 'list-status', 'fixed-slew-status', 'von-status',
                     'short-status', 'average-status'),
    }
    for feature, names in expected_extensions.items():
        if feature in selected:
            assert all(cases[name]['execution'] == 'live' for name in names)
        else:
            assert set(names).isdisjoint(cases)
    assert ('readback' in cases) == ('readback' in selected)
    for feature in ('readback', 'auxiliary-controls', 'list-cc'):
        if feature in selected:
            for name in expected_extensions[feature]:
                case = cases[name]
                assert case['command'] == 'contributor-settings'
                assert {'INP ON', '*TRG'}.isdisjoint(case['planned_writes'])
                assert all({'INP ON', '*TRG'}.isdisjoint(branch['writes'])
                           for branch in case.get('conditional_writes', []))
    if not plan_only:
        assert 'requires an interactive console' in result.stdout
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    assert all(case.get('execution') in (None, 'live') for case in cases.values())
    assert all(case['command'] != 'pytest' for case in cases.values())
    if 'measurement-extensions' in selected:
        assert 'MEAS:VOLT:MIN?' in cases['measurement-extensions-min-max']['queries']
        assert 'SENS:AVER:COUN 8' in cases['measurement-extensions-average']['planned_writes']
    if 'list-cc' in selected:
        trial = cases['list-cc-settings']
        assert trial['deadline_ms'] == 300000
        assert all(not any(write.startswith('FUNC <original>') for write in branch['writes'])
                   for branch in trial['conditional_writes'])
        assert 'LIST:WID? {step}' in trial['queries']
        assert trial['planned_writes'].count(f'LIST:SAV {slot}') == 2
        assert trial['planned_writes'].count(f'LIST:RCL {slot}') == 2
        assert 'CURR:SLEW:STAT?' in trial['queries']
        assert ['LIST:WID 1,<original>'] in [branch['writes'] for branch in trial['conditional_writes']]
        restoration = next(branch['writes'] for branch in trial['conditional_writes']
                           if branch['writes'][0].startswith('LIST:RANG '))
        assert {write.split()[0] for write in restoration} == {
            'LIST:RANG', 'LIST:COUN', 'LIST:STEP', 'LIST:LEV', 'LIST:SLEW', 'LIST:WID',
        }
        assert 'error_code' not in trial
        if mode == 'full':
            assert list(cases).index('trigger-restore') < list(cases).index('list-cc-settings')
            assert list(cases).index('workflow-cc-discharge') < list(cases).index('protection-start-state')
            assert list(cases).index('trigger-restore') < list(cases).index('average-status')
    if 'auxiliary-controls' in selected:
        if mode == 'full':
            for name, prior in (('von', 'von-status'), ('short', 'short-status'), ('slew', 'fixed-slew-status')):
                alias = cases[f'auxiliary-controls-{name}']
                assert alias['reuse_from'] == prior
                assert alias['planned_writes'] == alias['queries'] == alias['conditional_writes'] == []
        else:
            assert {'VOLT:ON?', 'VOLT:LATC?'} <= set(cases['auxiliary-controls-von']['queries'])
            short = cases['auxiliary-controls-short']
            assert short['planned_writes'] == ['SYST:REM', 'INP:SHOR 1', 'INP:SHOR 0']
            assert short['conditional_writes'][0]['writes'] == ['SYST:REM', 'INP OFF']
            assert not any(write.startswith('CURR:RANG ') for write in cases['auxiliary-controls-slew']['planned_writes'])
    needs_handoff = mode in ('sequence,auxiliary-controls,list-cc', 'cv,list-cc',
                             'cr,auxiliary-controls', 'transient-cw,readback,list-cc')
    assert ('isolated-fixed-cc-handoff' in cases) == needs_handoff
    if needs_handoff:
        handoff = cases['isolated-fixed-cc-handoff']
        names = list(cases)
        assert handoff['command'] == 'contributor-settings'
        expected_origin = ('CW' if 'sequence' in mode or 'transient-cw' in mode else
                           'CV' if mode.startswith('cv,') else 'CR')
        assert handoff['arguments'][handoff['arguments'].index('--origin-function') + 1] == expected_origin
        assert handoff['conditional_writes'][0]['writes'] == ['SYST:REM', 'FUNC CURR']
        assert handoff['planned_writes'] == []
        first = 'auxiliary-controls-von' if 'auxiliary-controls' in mode else 'list-cc-settings'
        assert names.index('isolated-fixed-cc-handoff') + 1 == names.index(first)
        if 'sequence' in mode:
            assert names.index('sequence-cw') < names.index('isolated-fixed-cc-handoff')
        if 'readback' in mode:
            assert names.index('average-status') < names.index('isolated-fixed-cc-handoff')
    if 'workflow' in selected:
        assert cases['workflow-measure-log']['queries'][:2] == ['*IDN?', 'INP:STAT?']
        assert cases['workflow-measure-until']['queries'] == ['*IDN?', 'INP:STAT?', 'MEAS:VOLT?']
        for name, timeout in [('workflow-measure-until', '2'), ('workflow-measure-until-automatic', '5')]:
            args = cases[name]['arguments']
            assert args[args.index('--window-size') + 1] == '3'
            assert args[args.index('--match-ratio') + 1] == '100'
            assert args[args.index('--timeout-s') + 1] == timeout
        for kind in ('log', 'until'):
            requested = cases[f'workflow-measure-{kind}-automatic']['arguments']
            assert requested[requested.index('--csv') + 1] == '<redacted>'
            requested = cases[f'workflow-measure-{kind}-maintain-on']['arguments']
            assert requested[requested.index('--csv') + 1] == '<redacted>'
        maintained = cases['workflow-measure-until-maintain-on']['arguments']
        assert '--window-size' not in maintained and '--match-ratio' not in maintained
        assert maintained[maintained.index('--timeout-s') + 1] == '2'
        for name in ('workflow-cc-timed-load', 'workflow-cc-discharge',
                     'workflow-measure-log-maintain-on', 'workflow-measure-until-maintain-on'):
            assert {'INP ON', 'INP OFF'} <= set(cases[name]['planned_writes'])
            assert {'*IDN?', 'INP:STAT?', 'FUNC:MODE?', 'FUNC?', 'CURR:RANG?', 'CURR?', 'TRAN?',
                    'INP:SHOR:STAT?', 'INP:TIM?'} <= set(cases[name]['queries'])
            assert 'error_code' not in cases[name]
