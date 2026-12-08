"""The CLI must not bypass Core safety or change existing JSON error behavior."""
import json

import pytest

from electronicload_tool_cli.cli import main
from electronicload_tool_cli import cli
from electronicload_tool_core.control import INPUT_TIMER_COMMANDS, LIST_COMMANDS


@pytest.mark.parametrize('mode', ['simulate', 'dry-run'])
def test_average_cli_json_and_text(capsys, mode):
    for command, args in [('set-average', ['--count', '16']), ('average-status', [])]:
        assert main([command, '--' + mode, '--json', *args]) == 0
        output = capsys.readouterr()
        payload = json.loads(output.out)
        assert payload['ok'] and payload['command'] == command and output.err == ''
        if mode == 'dry-run':
            assert payload['result']['hardware_access'] is False
        else:
            # Each standalone invocation starts with fresh simulator state.
            assert payload['result'] == {'average_count': 16 if args else 2}
    assert main(['average-status', '--simulate']) == 0
    assert 'average_count: 2' in capsys.readouterr().out


@pytest.mark.parametrize('args', [[], ['--count', '1'], ['--count', '17'], ['--count', '2.0'],
                                 ['--count', 'NaN'], ['--count', 'true']])
def test_average_cli_invalid_count(fake_visa, capsys, args):
    assert main(['set-average', '--simulate', '--json', *args]) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)['ok'] is False and output.err == ''
    assert fake_visa.calls == []

def test_average_contributor_cli_requires_confirmation_and_input_off(fake_visa, capsys):
    resource = 'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR'
    args = ['set-average', '--count', '8', '--resource', resource, '--json']
    scope = ['--hardware-validation', 'measurement-extensions']
    assert main([*args, *scope]) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'confirmation_required'
    assert fake_visa.calls == []

    writes = []
    fake_visa.session.write = writes.append
    assert main([*args, *scope, '--confirm']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'input_not_off'
    assert writes == []

    fake_visa.responses.update({'INP:STAT?': '0', 'SENS:AVER:COUN?': '8'})
    assert main([*args, *scope, '--confirm']) == 0
    result = json.loads(capsys.readouterr().out)['result']
    assert result['average_count'] == 8 and result['validation_only']
    assert writes == ['SYST:REM', 'SENS:AVER:COUN 8']


@pytest.mark.parametrize('mode', ['simulate', 'dry-run'])
@pytest.mark.parametrize('command,field,value,expected', [
    ('set-cc', 'current', '2.5', 'low'), ('set-cc', 'current', '10', 'high'),
    ('set-cv', 'voltage', '12', 'low'), ('set-cv', 'voltage', '24', 'high'),
    ('set-cr', 'resistance', '10', 'low'), ('set-cr', 'resistance', '100', 'high'),
])
def test_fixed_auto_cli_json(capsys, mode, command, field, value, expected):
    assert main([command, '--' + mode, '--' + field, value, '--range', 'auto', '--json']) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)['result']['range'] == expected
    assert output.err == ''


@pytest.mark.parametrize('command,field,value', [
    ('set-cc', 'current', '1'), ('set-cv', 'voltage', '5'), ('set-cr', 'resistance', '10'),
])
def test_fixed_range_still_required_and_help_lists_auto(capsys, command, field, value):
    assert main([command, '--dry-run', '--' + field, value, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'argument_error'
    with pytest.raises(SystemExit) as error:
        main([command, '--help'])
    assert error.value.code == 0
    assert '{auto,low,high}' in capsys.readouterr().out


@pytest.mark.parametrize('selection,code', [('auto', 'no_matching_range'),
                                          ('low', 'invalid_current_resolution'),
                                          ('high', 'invalid_current_resolution')])
def test_fixed_cc_cli_preserves_original_decimal(capsys, selection, code):
    assert main(['set-cc', '--dry-run', '--current', '1.0000000000000000001',
                 '--range', selection, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == code
    assert main(['set-cc', '--dry-run', '--current', 'text',
                 '--range', selection, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'argument_error'


def test_new_simulation_and_json(capsys):
    assert main(['set-cc','--simulate','--current','1.5','--range','low','--json'])==0
    p=json.loads(capsys.readouterr().out)
    assert p['result']['range']=='low' and p['result']['current_a']==1.5
    assert main(['input-on','--simulate','--confirm','--json'])==0
    assert json.loads(capsys.readouterr().out)['result']['input_state']=='ON'
    assert main(['input-off','--simulate','--json'])==0
    assert json.loads(capsys.readouterr().out)['result']['input_state']=='OFF'


def test_refusal_and_no_hardware(capsys):
    assert main(['set-cc','--dry-run','--current','1.5','--range','low','--json'])==0
    assert json.loads(capsys.readouterr().out)['result']['hardware_access'] is False
    assert main(['input-on','--simulate','--json'])==2
    assert json.loads(capsys.readouterr().out)['error']['code']=='confirmation_required'
    assert main(['set-cc','--current','1.5','--range','low','--json'])==2
    assert json.loads(capsys.readouterr().out)['error']['code']=='missing_resource'
    assert main(['set-cc','--resource','USB0::0xFFFF::0x0001::SYNTHETIC::INSTR',
                 '--current','1.5','--range','low',
                 '--safety-config','old.toml','--json'])==2
    assert json.loads(capsys.readouterr().out)['error']['code']=='argument_error'


def test_manifest_static(capsys):
    assert main(['manifest', '--json']) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest['schema_version'] == 2
    assert manifest['worker_protocol']['schema_versions'] == [3]
    assert manifest['execution'] == {'model': 'multi_job', 'context_binding': 'per_command'}
    assert manifest['features'] == {
        'common.async_jobs': {'contract_version': 1},
        'common.job_cancel': {'contract_version': 1, 'commands': ['trace-start']},
    }
    commands = manifest['commands']
    for command in ('set-cc', 'set-cv', 'set-cr', 'set-cr-led'):
        assert commands[command] == {
            'kind': 'async_job', 'range_options': ['auto', 'low', 'high']}
    for command in (
        'trace-configure', 'trace-start', 'sequence', 'set-cw',
        'set-von', 'von-status', 'short-on', 'short-off', 'short-status',
        'cr-led-status', 'current-slow-rise-enable', 'current-slow-rise-disable',
        'current-slow-rise-status',
        'measure-min-max', 'measure-discharge', 'set-average', 'average-status',
        'set-transient-cc', 'set-transient-cv', 'set-transient-cr', 'set-transient-cw',
        'transient-enable', 'transient-trigger', 'transient-disable', 'transient-status',
        *LIST_COMMANDS,
    ):
        assert commands[command] == {'kind': 'async_job'}
    assert all(commands[command]['kind'] == 'async_job' for command in INPUT_TIMER_COMMANDS)


@pytest.mark.parametrize('extra,code', [
    ([], 'argument_error'), (['--vdrop', '-1'], 'invalid_vdrop'),
    (['--vdrop', 'NaN'], 'invalid_vdrop'),
])
def test_cr_led_cli_requires_finite_nonnegative_vdrop(capsys, extra, code):
    assert main(['set-cr-led', '--resistance', '50', '--range', 'auto', '--simulate',
                 '--json', *extra]) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == code


@pytest.mark.parametrize('command', ['set-cr-led', 'cr-led-status', 'current-slow-rise-enable',
                                    'current-slow-rise-disable', 'current-slow-rise-status'])
def test_cr_led_and_slow_rise_cli_override_cannot_open_live(capsys, fake_visa, command):
    arguments = ['--resistance', '50', '--range', 'auto', '--vdrop', '1'] if command == 'set-cr-led' else []
    assert main([command, '--resource', 'TCPIP0::unsupported.invalid::INSTR',
                 '--validation-allow-pending-live-support', '--json', *arguments]) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'invalid_resource'
    assert fake_visa.calls == []


def test_normal_live_cli_control_dispatches_without_validation_override(monkeypatch, capsys):
    observed = {}

    def fake_control(command, **kwargs):
        observed.update(command=command, **kwargs)
        return {'input_state': 'OFF'}

    monkeypatch.setattr(cli, 'control_execute', fake_control)
    assert main(['input-off', '--resource',
                 'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['ok'] is True and payload['result']['input_state'] == 'OFF'
    assert observed['command'] == 'input-off'
    assert observed['validation'] is False


def test_live_cli_forwards_to_shared_core(monkeypatch, capsys):
    observed = []

    def fake_control(command, **kwargs):
        observed.append((command, kwargs))
        return {'input_state': 'OFF' if command == 'set-cc' else 'ON'}

    monkeypatch.setattr(cli, 'control_execute', fake_control)
    resource = 'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR'
    assert main(['set-cc', '--resource', resource, '--current', '0.1',
                 '--range', 'low', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['ok'] is True
    assert main(['input-on', '--resource', resource, '--confirm', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['ok'] is True
    assert [command for command, _ in observed] == ['set-cc', 'input-on']
    assert all('safety_config' not in kwargs for _, kwargs in observed)
    assert observed[1][1]['confirmed'] is True


def test_cv_cli_simulation_and_live_refusal(capsys):
    assert main(['set-cv', '--simulate', '--voltage', '5', '--range', 'low',
                 '--json']) == 0
    result = json.loads(capsys.readouterr().out)['result']
    assert result['input_state'] == 'OFF'
    assert result['voltage_v'] == 5
    assert result['range'] == 'low'

    assert main(['set-cv', '--dry-run', '--voltage', '50', '--range', 'high',
                 '--json']) == 0
    result = json.loads(capsys.readouterr().out)['result']
    assert result['hardware_access'] is False
    assert result['voltage_v'] == 50

    assert main(['set-cv', '--resource',
                 'TCPIP0::unsupported.invalid::INSTR',
                 '--voltage', '5', '--range', 'low', '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'invalid_resource'


@pytest.mark.parametrize('mode', ['simulate', 'dry-run'])
@pytest.mark.parametrize('range_name,resistance', [('low', '1.23456789'), ('high', '123.456789')])
def test_cr_cli_offline_json(capsys, mode, range_name, resistance):
    assert main(['set-cr', f'--{mode}', '--resistance', resistance,
                 '--range', range_name, '--json']) == 0
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert output.err == ''
    assert payload['ok'] is True and payload['command'] == 'set-cr'
    assert payload['mode'] == mode
    result = payload['result']
    assert result['resistance_ohm'] == float(resistance)
    assert result['range'] == range_name
    if mode == 'simulate':
        assert result['input_state'] == 'OFF'
    else:
        assert result['hardware_access'] is False


@pytest.mark.parametrize('arguments,code', [
    (['--resistance', '5'], 'argument_error'),
    (['--range', 'low'], 'argument_error'),
    (['--resistance', '5', '--range', 'unknown'], 'argument_error'),
    (['--resistance', 'NaN', '--range', 'low'], 'invalid_resistance'),
    (['--resistance', 'text', '--range', 'low'], 'invalid_resistance'),
    (['--resistance', '10.000000000000000001', '--range', 'low'], 'resistance_out_of_range'),
])
def test_cr_cli_invalid_arguments_are_json_errors(capsys, arguments, code):
    assert main(['set-cr', '--dry-run', *arguments, '--json']) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)['error']['code'] == code
    assert output.err == ''


@pytest.mark.parametrize('override', [[], ['--validation-allow-pending-live-support']])
def test_cr_cli_live_refusal(capsys, override):
    assert main(['set-cr', '--resource', 'TCPIP0::unsupported.invalid::INSTR',
                 '--resistance', '5', '--range', 'low', *override, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'invalid_resource'


def test_cr_cli_text_and_help(capsys):
    with pytest.raises(SystemExit) as error:
        main(['set-cr', '--help'])
    assert error.value.code == 0
    output = capsys.readouterr().out
    assert '--resistance' in output and '--range' in output
    assert main(['set-cr', '--simulate', '--resistance', '5', '--range', 'low']) == 0
    output = capsys.readouterr()
    assert 'resistance_ohm: 5.0' in output.out
    assert output.err == ''


@pytest.mark.parametrize('mode', ['simulate', 'dry-run'])
def test_cw_cli_offline_json(capsys, mode):
    assert main(['set-cw', f'--{mode}', '--power', '12.34', '--json']) == 0
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert output.err == ''
    assert payload['ok'] is True and payload['command'] == 'set-cw'
    assert payload['mode'] == mode
    result = payload['result']
    assert result['power_w'] == 12.34 and 'range' not in result
    if mode == 'simulate':
        assert result['input_state'] == 'OFF' and result['function'] == 'POW'
    else:
        assert result['hardware_access'] is False


@pytest.mark.parametrize('arguments,code', [
    ([], 'argument_error'),
    (['--power', '5', '--range', 'low'], 'argument_error'),
    (['--power', 'NaN'], 'invalid_power'),
    (['--power', 'text'], 'invalid_power'),
    (['--power', '-0.01'], 'power_out_of_range'),
    (['--power', '250.000000000000000001'], 'power_out_of_range'),
    (['--power', '12.340000000000000001'], 'invalid_power_resolution'),
])
def test_cw_cli_invalid_arguments_are_json_errors(capsys, arguments, code):
    assert main(['set-cw', '--dry-run', *arguments, '--json']) == 2
    output = capsys.readouterr()
    assert json.loads(output.out)['error']['code'] == code
    assert output.err == ''


@pytest.mark.parametrize('override', [[], ['--validation-allow-pending-live-support']])
def test_cw_cli_live_refusal(capsys, override):
    assert main(['set-cw', '--resource', 'TCPIP0::unsupported.invalid::INSTR',
                 '--power', '5', *override, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'invalid_resource'


def test_cw_cli_text_and_help(capsys):
    with pytest.raises(SystemExit) as error:
        main(['set-cw', '--help'])
    assert error.value.code == 0
    output = capsys.readouterr().out
    assert '--power' in output and '--range' not in output
    assert main(['set-cw', '--simulate', '--power', '5']) == 0
    output = capsys.readouterr()
    assert 'power_w: 5.0' in output.out
    assert output.err == ''


@pytest.mark.parametrize('power,code', [
    ('12.3400', None),
    ('12.340000000000000001', 'invalid_power_resolution'),
    ('250.000000000000000001', 'power_out_of_range'),
])
def test_cw_cli_send_command_preserves_power_validation(monkeypatch, capsys, power, code):
    sent = []

    def fake_request(url, path, body):
        sent.append(body)
        return 202, {'status': 'accepted'}

    monkeypatch.setattr(cli, 'worker_request', fake_request)
    exit_code = main(['send-command', '--url', 'http://127.0.0.1:12345/command',
                     '--worker-command', 'set-cw', '--arguments-json', '{"power":' + power + '}',
                     '--context-json', '{"mode":"simulate","planning_model_id":"itech-it8812c"}',
                     '--json'])
    payload = json.loads(capsys.readouterr().out)
    if code:
        assert exit_code == 2 and payload['error']['code'] == code
        assert sent == []
    else:
        assert exit_code == 0 and payload['status'] == 'accepted'
        assert sent[0]['arguments'] == {'power': 12.34}


@pytest.mark.parametrize('arguments,expected', [
    (['set-cc', '--simulate', '--current', '1', '--range', 'auto',
      '--rise-slew', '0.100000000000000000001', '--fall-slew', '0.2'],
     {'rise_slew_a_per_us': '0.100000000000000000001', 'fall_slew_a_per_us': '0.2'}),
    (['set-von', '--simulate', '--voltage', '10.000000000000000000001', '--latch', 'off'],
     {'threshold_v': '10.000000000000000000001', 'latch': 'off'}),
    (['von-status', '--simulate'], {'threshold_v': '0', 'latch': 'on'}),
    (['short-status', '--simulate'], {'short_state': 'OFF'}),
    (['short-off', '--simulate'], {'short_state': 'OFF'}),
    (['short-on', '--dry-run'], {'command': 'short-on', 'hardware_access': False}),
])
def test_fixed_slew_von_short_cli_results(capsys, arguments, expected):
    assert main([*arguments, '--json']) == 0
    output = capsys.readouterr()
    result = json.loads(output.out)['result']
    assert {key: result[key] for key in expected} == expected
    assert output.err == ''


@pytest.mark.parametrize('arguments,code', [
    (['set-cc', '--simulate', '--current', '1', '--range', 'low', '--rise-slew', '0.1'],
     'argument_error'),
    (['set-von', '--simulate', '--voltage', '10'], 'argument_error'),
    (['short-on', '--simulate'], 'input_not_on'),
    (['set-cc', '--current', '1', '--range', 'low', '--rise-slew', '0.1', '--fall-slew', '0.2',
      '--hardware-validation', 'cv', '--resource', 'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR'],
     'unsupported_live_scope'),
    (['short-off', '--validation-allow-pending-live-support',
      '--resource', 'TCPIP0::unsupported.invalid::INSTR'], 'invalid_resource'),
])
def test_fixed_slew_von_short_cli_refusal(capsys, arguments, code):
    assert main([*arguments, '--json']) == 2
    assert json.loads(capsys.readouterr().out)['error']['code'] == code


def test_sequence_file_live_refusal(tmp_path, capsys):
    file = tmp_path / "sequence.json"
    file.write_text(
        '{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":{"current":0.1,'
        '"range":"auto"}},{"action":"input-on","arguments":{}},{"action":"input-off","arguments":{}}]}',
        encoding="utf-8",
    )
    args = ["sequence", "--file", str(file)]
    assert main(args + ["--validation-allow-pending-live-support", "--confirm"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "missing_resource"


def test_sequence_file_preserves_original_decimal(tmp_path, capsys):
    file = tmp_path / "sequence.json"
    file.write_text(
        '{"version":1,"loop_count":1,"steps":[{"action":"set-cc","arguments":'
        '{"current":0.10000000000000000001,"range":"low"}}]}', encoding="utf-8",
    )
    assert main(["sequence", "--file", str(file), "--dry-run"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["details"]["reason"] == "invalid_current_resolution"
