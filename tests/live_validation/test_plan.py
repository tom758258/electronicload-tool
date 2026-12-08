"""Validation plan, mode selection, resource and refusal contracts."""
import json
from pathlib import Path
import re

import pytest

from ._support import (
    ASRL, FULL_MODES, RESOURCE, ROOT, assert_report, assert_selected_modes_plan,
    assert_validation_average_plan, assert_validation_trigger_plan,
)


@pytest.mark.parametrize('extra', [['-SourceCurrentLimitA', '1'], ['-SourceVoltageLimitV', '6']])
@pytest.mark.parametrize('mode,expected', [
    ('protection', 'Sequence and Protection require a dedicated 5 V / 0.8 A source.'),
    ('workflow', 'Contributor Workflow load trials require a dedicated 5 V / 0.8 A source.'),
])
def test_source_precheck_rejects_overrides(run_script, mode, expected, extra):
    result = run_script(['-Modes', mode, '-PlanOnly', *extra])
    assert result.returncode == 2
    assert expected in result.stdout


@pytest.mark.parametrize('modes', [('cr-led',), ('current-slow-rise',), ('cr-led', 'current-slow-rise')])
def test_cr_led_slow_rise_script_plans_and_refuses_unattended(run_script, modes):
    result = run_script(['-Modes', ','.join(modes)])
    report = assert_report(result, 'BLOCKED', modes)
    assert all(case['command'] != 'input-on' for case in report['cases'])
    assert 'requires an interactive console' in result.stdout


@pytest.mark.parametrize('current', ['0', '3', '0.1000000000000000001'])
def test_fixed_auto_script_current_bounds_and_no_rounding(run_script, current):
    result = run_script(['-PlanOnly', '-Modes', 'cc', '-Current', current], source_limits=False)
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'Report:' not in result.stdout


@pytest.mark.parametrize('selection,modes', [
    ('cv', ('cv',)), ('cr', ('cr',)), ('cw', ('cw',)),
    ('transient-cv', ('transient-cv',)), ('transient-cr', ('transient-cr',)),
    ('transient-cw', ('transient-cw',)), ('CV,cc,cv', ('cc', 'cv')),
])
def test_hardware_script_mode_plans(run_script, selection, modes):
    token = '0.000020000000000000000001'
    extra = ['-PlanOnly', '-Modes', selection]
    if selection == 'cv':
        # CC and Transient CC settings must not affect a CV-only plan.
        extra += ['-Current', '3', '-LevelA', '3']
    resistance = '10.000000000000000001'
    if selection == 'cr':
        extra += ['-ResistanceHigh', resistance]
    if selection == 'CV,cc,cv':
        extra += ['-Voltage', '12.0000']
    if selection.startswith('transient-'):
        extra += ['-WidthA', token, '-PulseWidth', token]
    if selection == 'transient-cv':
        extra += ['-Verbose']
    result = run_script(extra)
    report = assert_report(result, 'PLAN ONLY', modes)
    cases = {case['name']: case for case in report['cases']}
    if selection == 'cv':
        assert report['declared_source_limits']['current_a'] == 0.8
        assert report['declared_source_limits']['voltage_v'] == 5
        for name in ('cv-low-setup', 'cv-high-setup'):
            args = cases[name]['arguments']
            assert args[args.index('--voltage') + 1] == '3'
    if selection == 'cr':
        args = cases['cr-auto-high-setup']['arguments']
        assert args[args.index('--resistance') + 1] == resistance
    if selection == 'CV,cc,cv':
        args = cases['cv-auto-setup']['arguments']
        assert args[args.index('--voltage') + 1] == '12.0000'
    if selection.startswith('transient-'):
        scope = selection.removeprefix('transient-')
        case = cases[f'transient-{scope}-continuous-setup']
        assert case['arguments'][case['arguments'].index('--width-a') + 1] == token
        if scope in ('cv', 'cr'):
            assert case['expected_range'] == ('low' if scope == 'cv' else 'high')
        for case in cases.values():
            assert '--rise-slew' not in case['arguments'] and '--fall-slew' not in case['arguments']
            if case['command'] == 'set-transient-cw':
                assert '--range' not in case['arguments']
    if selection == 'transient-cv':
        for name in ('transient-cv-continuous-setup', 'transient-cv-pulse-setup',
                     'transient-cv-toggle-setup'):
            args = cases[name]['arguments']
            assert args[args.index('--level-a') + 1] == '3'
            assert args[args.index('--level-b') + 1] == '4'
        assert 'transient-cv-continuous-setup:' in result.stdout
        assert '--validation-settings-json' in result.stdout
        assert result.stdout.count('Report: ') == 1


@pytest.mark.validation_safety
def test_default_usb_and_explicit_asrl_full_plan_share_the_matrix(run_script):
    usb = run_script(['-PlanOnly'])
    asrl = run_script(['-Connection', 'asrl', '-Modes', 'full', '-PlanOnly'], resource=ASRL)
    reports = []
    for result, connection, resource in ((usb, 'usb', RESOURCE), (asrl, 'asrl', ASRL)):
        assert_selected_modes_plan(result, 'full', connection, resource, True)
        assert result.returncode == 0, result.stdout + result.stderr
        path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
        report_text = path.read_text(encoding='utf-8-sig')
        assert resource not in report_text + result.stdout and str(ROOT) not in report_text
        report = json.loads(report_text)
        assert report['connection'] == connection and report['resource'] == '<redacted>'
        assert report['overall_status'] == 'PLAN ONLY' and report['hardware_touched'] is False
        assert report['prechecks']['identify'] == 'NOT RUN'
        assert report['prechecks']['plan'] == 'PASS'
        for case in report['cases']:
            arguments = case.get('arguments', [])
            for index, argument in enumerate(arguments):
                if argument in ('--validation-settings-json', '--arguments-json'):
                    arguments[index + 1] = json.loads(arguments[index + 1])
        reports.append(report)

    expected = FULL_MODES
    assert reports[0]['modes'] == reports[1]['modes'] == expected
    cases = reports[0]['cases']
    assert cases == reports[1]['cases']
    names = [case['name'] for case in cases]
    assert len(names) == len(set(names))
    assert reports[0]['summary_counts'] == reports[1]['summary_counts'] == {
        'total': len(names), 'passed': 0, 'failed': 0, 'skipped': 0, 'not_run': len(names),
    }
    assert all(case['status'] == 'NOT RUN' for case in cases)
    assert not any(name.startswith('trigger-manual-') for name in names)
    for name in ('timer-on', 'trace-powered-on', 'cr-led-set', 'slow-rise-enable',
                 'trigger-hold-on', 'trigger-external-on', 'trigger-restore'):
        assert name in names
    assert names.index('trigger-snapshot') < names.index('scpi-version') < names.index('readback')
    assert names.index('protection-start-state') < names.index('trigger-restore') < names.index('average-status')
    assert names.index('protection-prepare-cc-readback') < names.index('protection-software-current-original')
    assert names.index('protection-default-hardware-power-final') < names.index('sequence-cc')
    assert names.index('sequence-cw') < names.index('set-cc-high')
    assert all(case.get('execution') in (None, 'live') for case in cases)
    assert all(case['command'] != 'pytest' for case in cases)
    by_name = {case['name']: case for case in cases}
    assert_validation_average_plan(by_name, True, True)
    assert_validation_trigger_plan(by_name, expected)
    assert names.index('trigger-restore') < names.index('measurement-extensions-average') < names.index('average-status')
    for name in ('fixed-slew-status', 'von-status', 'short-status', 'average-status'):
        case = by_name[name]
        assert case['command'] == 'contributor-settings' and case['execution'] == 'live'
        assert '--readback-trial' in case['arguments'] and '--confirm-isolated' in case['arguments']


def test_hardware_script_powershell_mode_array(run_script):
    override = run_script([
        '-PlanOnly', '-Current', '1',
        '-LevelA', '0.9', '-LevelB', '1',
        '-SourceCurrentLimitA', '1.2', '-SourceVoltageLimitV', '12',
    ], mode_array='cc,transient-cc')
    report = assert_report(override, 'PLAN ONLY', ('cc', 'transient-cc'))
    assert report['declared_source_limits']['current_a'] == 1.2
    assert report['declared_source_limits']['voltage_v'] == 12
    assert 'Selected modes:' in override.stdout
    assert 'transient-continuous-auto-setup:' not in override.stdout
    assert '--validation-settings-json' not in override.stdout
    assert override.stdout.count('Report: ') == 1


@pytest.mark.parametrize('selection', ['unknown', 'cc,unknown', '', 'full,cc'])
def test_hardware_script_invalid_modes(run_script, selection):
    result = run_script(['-PlanOnly', '-Modes', selection])
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'Select full or one or more of:' in result.stdout
    assert 'Report:' not in result.stdout  # Rejected before planning any cases.


@pytest.mark.parametrize('selection', ['cc', 'transient-cc'])
def test_hardware_script_unattended_refusal(run_script, selection):
    extra = ['-LevelA', '3'] if selection == 'cc' else []
    result = run_script(['-Modes', selection, *extra])
    assert_report(result, 'BLOCKED', (selection,))
    assert 'requires an interactive console' in result.stdout


@pytest.mark.parametrize('parameter,value', [
    ('-SourceCurrentLimitA', '0'),
    ('-SourceCurrentLimitA', '2.1'),
    ('-SourceVoltageLimitV', '0'),
    ('-SourceVoltageLimitV', '18.1'),
])
def test_hardware_script_rejects_invalid_source_limits(run_script, parameter, value):
    result = run_script(['-PlanOnly', '-Modes', 'cc', parameter, value])
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'Declared source limits must be' in result.stdout
    assert 'Report:' not in result.stdout


@pytest.mark.parametrize('selection,extra', [
    ('cc', ['-Current', '0.9']),
    ('trace', ['-Current', '0.9']),
    ('transient-cc', ['-LevelA', '0.9']),
    ('transient-cc', ['-LevelB', '0.9']),
])
def test_hardware_script_current_respects_source_limit(run_script, selection, extra):
    result = run_script(['-PlanOnly', '-Modes', selection, *extra])
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'must not exceed the declared source current limit' in result.stdout
    assert 'Report:' not in result.stdout


@pytest.mark.parametrize('scope,args', [
    ('transient-cv', ['-VoltageLevelA', '18.001']),
    ('transient-cr', ['-ResistanceLevelA', '5']),
    ('transient-cw', ['-PowerLevelA', '1.000000000000000001']),
    ('transient-cw', ['-WidthA', '0.000019']),
])
def test_new_transient_script_refuses_invalid_setup(run_script, scope, args):
    result = run_script(['-PlanOnly', '-Modes', scope, *args])
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'Report:' not in result.stdout


def test_trace_validation_script_plan_only_and_noninteractive_refusal(run_script):
    planned = run_script(['-Modes', 'trace'])
    assert planned.returncode == 2, planned.stdout + planned.stderr
    assert 'requires an interactive console' in planned.stdout
    paths = re.findall(r'Report: (.+?/shareable/report\.json)', planned.stdout)
    assert paths, planned.stdout
    report = json.loads(Path(paths[-1]).read_text(encoding='utf-8-sig'))
    assert report['overall_status'] == 'BLOCKED' and report['prechecks']['plan'] == 'PASS'
    assert report['hardware_touched'] is False
    assert report['trace_start_deadline_ms'] == 120000
    cases = {case['name']: case for case in report['cases']}
    assert len(cases) == 28
    assert_validation_average_plan(cases, True)
    assert_validation_trigger_plan(cases, ['trace'])
    assert report['trigger_restore_status'] == 'NOT RUN'
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    assert sum(case['command'] == 'trace-configure' for case in cases.values()) == 5
    assert sum(case['command'] == 'trace-start' for case in cases.values()) == 5
    assert sum(case['command'] == 'trace-status' for case in cases.values()) == 5
    ordered = list(cases)
    assert ordered.index('trace-powered-configure') < ordered.index('trace-powered-status') < ordered.index('trace-powered-on')
    assert 'trace-powered-on' in cases and 'trace-powered-off' in cases
    assert cases['trace-powered-cc-handoff-from-cr']['arguments'] == [
        *cases['trace-powered-setup-cc']['arguments'], '--hardware-validation', 'cr-led',
    ]
    assert cases['trace-powered-cc-handoff-from-cr']['condition']
    assert not any('transient-' in name or name.startswith('cv-') for name in cases)
    assert cases['trace-powered-start']['arguments'][-1] == 'elapsed,delta'
    csv_args = cases['trace-powered-start']['arguments']
    assert csv_args[csv_args.index('--csv') + 1] == '<redacted>'
    assert RESOURCE not in Path(paths[-1]).read_text(encoding='utf-8-sig')
    assert not (Path(paths[-1]).parents[1] / 'trace-powered.csv').exists()


def test_configuration_readback_script_plan_and_noninteractive_refusal(run_script):
    expected = ['input-state', 'measure-off', 'readback',
                *(f'fixed-status-{mode}' for mode in ('cc', 'cv', 'cr', 'cw')),
                'transient-status', 'list-status', 'fixed-slew-status', 'von-status',
                'short-status', 'average-status']
    baseline = ['-ExpectedRiseSlew', '0.1', '-ExpectedFallSlew', '0.2',
                '-ExpectedVonThreshold', '0', '-ExpectedVonLatch', 'OFF',
                '-ExpectedShort', 'on', '-ExpectedAverageCount', '8']
    settings = {'fixed-slew-status': {'rise_slew_a_per_us': 0.1, 'fall_slew_a_per_us': 0.2},
                'von-status': {'threshold_v': 0, 'latch': 'off'}, 'short-status': {'short_state': 'ON'},
                'average-status': {'average_count': 8}}
    auto = run_script(['-Modes', 'readback'])
    assert auto.returncode == 2, auto.stdout + auto.stderr
    assert 'requires an interactive console' in auto.stdout
    auto_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', auto.stdout)[-1])
    auto_text = auto_path.read_text(encoding='utf-8-sig')
    auto_report = json.loads(auto_text)
    assert auto_report['overall_status'] == 'BLOCKED' and auto_report['validation_mode'] == 'live'
    assert auto_report['prechecks']['plan'] == 'PASS' and auto_report['modes'] == ['readback']
    assert auto_report['prechecks']['preflight'] == 'NOT RUN'
    assert auto_report['summary_counts']['total'] == auto_report['summary_counts']['not_run'] == len(expected)
    assert RESOURCE not in auto_text and not (auto_path.parents[1] / 'private').exists()
    assert [case['name'] for case in auto_report['cases']] == expected
    assert all(case['command'] == 'contributor-settings' and '--confirm-isolated' in case['arguments']
               and '--readback-trial' in case['arguments'] for case in auto_report['cases'][3:])
    assert all(case['status'] == 'NOT RUN' for case in auto_report['cases'])
    assert not auto_report['hardware_touched']
    assert auto_report['per_command_deadline_ms'] == 30000
    assert all(case.get('deadline_ms', 30000) == 30000 for case in auto_report['cases'])
    for case in auto_report['cases'][3:]:
        assert {'INP ON', '*TRG'}.isdisjoint(case['planned_writes'])
        assert all({'INP ON', '*TRG'}.isdisjoint(branch['writes'])
                   for branch in case.get('conditional_writes', []))
    planned = run_script(['-Modes', 'readback', '-PlanOnly', *baseline])
    assert planned.returncode == 0, planned.stdout + planned.stderr
    path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', planned.stdout)[-1])
    report = json.loads(path.read_text(encoding='utf-8-sig'))
    assert report['overall_status'] == 'PLAN ONLY' and report['hardware_touched'] is False
    assert report['prechecks']['plan'] == 'PASS'
    cases = report['cases']
    assert cases[0]['command'] == 'input-state'
    assert [case['name'] for case in cases] == expected
    assert [case['command'] for case in cases[3:7]] == ['fixed-status'] * 4
    assert all(case['arguments'] == ['--hardware-validation', 'readback'] for case in cases[2:])
    assert all(case['status'] == 'NOT RUN' for case in cases)
    for case in cases[-4:]:
        assert case['readback_comparison'] == 'NOT RUN'
        assert case['expected_readback'] == settings[case['name']]

    mixed = run_script(['-Modes', 'readback,auxiliary-controls', '-ExpectedRiseSlew', '0.1'])
    assert mixed.returncode == 2 and 'requires an interactive console' in mixed.stdout
    mixed_path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', mixed.stdout)[-1])
    mixed_report = json.loads(mixed_path.read_text(encoding='utf-8-sig'))
    assert mixed_report['overall_status'] == 'BLOCKED' and not mixed_report['hardware_touched']
    assert mixed_report['prechecks']['plan'] == 'PASS'
    assert mixed_report['prechecks']['preflight'] == 'NOT RUN'
    mixed_cases = {case['name']: case for case in mixed_report['cases']}
    assert list(mixed_cases) == [*expected, 'auxiliary-controls-von', 'auxiliary-controls-short',
                                 'auxiliary-controls-slew']
    assert all(case['status'] == 'NOT RUN' for case in mixed_cases.values())
    assert mixed_cases['input-state']['command'] == 'input-state'
    # The partial legacy baseline still has to show missing comparisons before refusal.
    for baseline_case in cases[2:]:
        case = mixed_cases[baseline_case['name']]
        assert case['command'] == baseline_case['command']
        assert case['arguments'] == baseline_case['arguments']
    for name in settings:
        case = mixed_cases[name]
        assert case['readback_comparison'] == 'NOT RUN'
        assert 'expected_readback' not in case and case['condition']
    for name in ('auxiliary-controls-von', 'auxiliary-controls-short', 'auxiliary-controls-slew'):
        case = mixed_cases[name]
        assert case['command'] == 'contributor-settings' and case['execution'] == 'live'
        assert 'reuse_from' not in case and '--readback-trial' not in case['arguments']


def test_sequence_plan_or_noninteractive_refusal(run_script):
    result = run_script(["-Modes", "sequence"])
    assert result.returncode == 2, result.stdout + result.stderr
    assert "requires an interactive console" in result.stdout
    paths = re.findall(r"Report: (.+?/shareable/report\.json)", result.stdout)
    assert paths, result.stdout + result.stderr
    path = Path(paths[-1])
    report_text = path.read_text(encoding="utf-8-sig")
    report = json.loads(report_text)
    assert report["overall_status"] == "BLOCKED" and report["prechecks"]["plan"] == "PASS"
    assert not report["hardware_touched"]
    assert RESOURCE not in report_text and not (path.parents[1] / "private").exists()
    assert all(case["status"] == "NOT RUN" for case in report["cases"])
    assert_validation_average_plan({case["name"]: case for case in report["cases"]}, True)
    cases = report["cases"][4:-1]
    assert [case["name"] for case in cases] == ["sequence-cc", "sequence-cv", "sequence-cr", "sequence-cw"]
    assert report["per_command_deadline_ms"] == 30000 and report["total_deadline_ms"] == 900000
    for case in cases:
        assert "<redacted>" in case["arguments"] and "--confirm" in case["arguments"]
        actions = [step["action"] for step in case["sequence_plan"]]
        assert actions == [
            case["name"].replace("sequence-", "set-"), "input-on", "input-state",
            "wait", "measure", "input-off", "input-state",
        ]
        assert case["sequence_plan"][3]["arguments"] == {"seconds": "0.25"}


@pytest.mark.parametrize('plan_only,serial', [
    (True, ['-SerialBaudRate', '19200', '-SerialDataBits', '7', '-SerialParity', 'even',
            '-SerialStopBits', '2', '-SerialFlowControl', 'none', '-SerialReadTermination', 'CRLF',
            '-SerialWriteTermination', 'LF']),
    (False, ['-SerialWriteTermination', 'CR']),
])
def test_asrl_mixed_mode_plan_and_noninteractive_refusal(run_script, plan_only, serial):
    result = run_script(['-Connection', 'asrl', '-Modes', 'cc,system-query,readback,sequence',
                         *serial, *(['-PlanOnly'] if plan_only else [])], resource=ASRL)
    assert result.returncode == (0 if plan_only else 2), result.stdout + result.stderr
    path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
    report_text = path.read_text(encoding='utf-8-sig')
    report = json.loads(report_text)
    assert report['overall_status'] == ('PLAN ONLY' if plan_only else 'BLOCKED')
    assert report['connection'] == 'asrl' and report['modes'] == [
        'cc', 'system-query', 'readback', 'sequence',
    ]
    assert report['serial_overrides'] == (
        {'baud_rate': '19200', 'data_bits': '7', 'parity': 'even', 'stop_bits': '2',
         'flow_control': 'none', 'read_termination': 'CRLF', 'write_termination': 'LF'}
        if plan_only else {'write_termination': 'CR'}
    )
    assert report['prechecks']['plan'] == 'PASS' and not report['hardware_touched']
    cases = {case['name']: case for case in report['cases']}
    assert {'set-cc-high', 'fixed-status-cv', 'sequence-cv', 'error'} <= cases.keys()
    assert all(case['status'] == 'NOT RUN' for case in cases.values())
    assert report['summary_counts']['total'] == report['summary_counts']['not_run'] == len(cases)
    assert report['resource'] == '<redacted>'
    summary = path.with_name('summary.md').read_text(encoding='utf-8-sig')
    assert ASRL not in report_text + summary + result.stdout and str(ROOT) not in report_text
    assert not (path.parents[1] / 'private').exists()
    if not plan_only:
        assert 'requires an interactive console' in result.stdout


@pytest.mark.parametrize('mode,connection,resource,plan_only', [
    ('workflow', 'usb', RESOURCE, True),
    ('workflow', 'asrl', ASRL, False),
    ('measurement-extensions', 'usb', RESOURCE, True),
    ('auxiliary-controls', 'usb', RESOURCE, True),
    ('list-cc', 'usb', RESOURCE, False),
    ('list-cc,protection', 'usb', RESOURCE, True),
    ('list-cc,input-timer', 'usb', RESOURCE, True),
    ('sequence,auxiliary-controls,list-cc', 'usb', RESOURCE, True),
    ('cv,list-cc', 'asrl', ASRL, True),
    ('cr,auxiliary-controls', 'usb', RESOURCE, True),
    ('transient-cw,readback,list-cc', 'usb', RESOURCE, True),
    ('trace,transient-cw', 'asrl', ASRL, True),
    ('list-cc,auxiliary-controls', 'asrl', ASRL, True),
    ('workflow,auxiliary-controls,list-cc,measurement-extensions', 'asrl', ASRL, False),
])
def test_selected_modes_never_use_simulation(run_script, mode, connection, resource, plan_only):
    flags = ['-Modes', mode, '-Connection', connection]
    slot = 2 if mode == 'list-cc,auxiliary-controls' else 1
    if slot != 1:
        flags += ['-ListScratchSlot', str(slot)]
    result = run_script([*flags, *(['-PlanOnly'] if plan_only else [])], resource=resource)
    assert_selected_modes_plan(result, mode, connection, resource, plan_only, slot)


@pytest.mark.parametrize('mode,plan_only', [
    ('workflow', False), ('workflow', True), ('readback', False),
    ('measurement-extensions', False), ('auxiliary-controls', False), ('list-cc', False),
])
def test_hardware_modes_require_resource(run_script, mode, plan_only):
    result = run_script(['-Modes', mode, *(['-PlanOnly'] if plan_only else [])], resource=None)
    assert result.returncode == 2, result.stdout + result.stderr
    assert 'explicit -Target and -Resource are required' in result.stdout
    assert 'Report:' not in result.stdout


def test_new_modes_deduplicate_and_leave_physical_cases_not_run(run_script):
    result = run_script(['-Modes', 'list-cc,readback,measurement-extensions,list-cc'])
    assert result.returncode == 2 and 'requires an interactive console' in result.stdout
    path = Path(re.findall(r'Report: (.+?/shareable/report\.json)', result.stdout)[-1])
    report = json.loads(path.read_text(encoding='utf-8-sig'))
    assert report['overall_status'] == 'BLOCKED' and report['hardware_touched'] is False
    assert report['modes'] == ['readback', 'measurement-extensions', 'list-cc']
    assert len({case['name'] for case in report['cases']}) == len(report['cases'])
    assert report['validation_mode'] == 'live'
    assert all(case.get('execution') in (None, 'live') for case in report['cases'])
    assert all(case['status'] == 'NOT RUN' and case['command'] != 'pytest' for case in report['cases'])


@pytest.mark.parametrize('extra,resource', [
    (['-Connection', 'asrl', '-Modes', 'cc'], None),
    (['-Connection', 'asrl', '-Modes', 'readback'], RESOURCE),
    (['-Modes', 'cc'], ASRL),
    (['-Modes', 'asrl-readonly'], RESOURCE),
    (['-Modes', 'cc', '-SerialBaudRate', '19200'], RESOURCE),
    (['-Connection', 'asrl', '-Modes', 'system-query', '-SerialStopBits', '3'], ASRL),
])
def test_asrl_script_rejects_unsafe_or_invalid_selection(run_script, extra, resource):
    result = run_script(['-PlanOnly', *extra], resource=resource)
    assert result.returncode == 2 and 'Report:' not in result.stdout, result.stdout + result.stderr
