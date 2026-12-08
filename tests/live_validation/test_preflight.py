"""Offline preflight script contracts."""
import os

import pytest


def test_default_offline_preflight(run_script):
    # Keep the existing Windows PowerShell 5.1 boundary, with the child VISA blocker.
    result = run_script([], preflight=True, windows_powershell=True)
    assert result.returncode == 0, result.stdout + result.stderr
    for marker in (
        'PASS: Basic Workflow offline preflight',
        'PASS: Software Sequence offline preflight',
        'PASS: Readback preflight',
        'PASS: Input Timer preflight',
        'PASS: Fixed CC Slew, VON and Short preflight',
        'PASS: Fixed Auto required Range, manual High, LIVE refusal and Manifest',
        'PASS: Transient Auto High fallback and exact slew reporting',
        'PASS: offline control commands and Worker manifest',
    ):
        assert marker in result.stdout
    for mode in ('cv', 'cr', 'cw'):
        assert f'PASS: set-transient-{mode}' in result.stdout


def test_fixed_auto_offline_preflight(run_script):
    result = run_script(['-FixedAutoOnly'], preflight=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.rstrip().endswith('PASS: Fixed Auto required Range, manual High, LIVE refusal and Manifest')


def test_protection_offline_preflight(run_script):
    preflight = run_script(['-ProtectionOnly'], preflight=True)
    assert preflight.returncode == 0, preflight.stdout + preflight.stderr
    assert preflight.stdout.rstrip().endswith('PASS: Protection preflight')


def test_cr_led_slow_rise_offline_preflight(run_script):
    result = run_script(['-CrLedSlowRiseOnly'], preflight=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.rstrip().endswith('PASS: CR-LED and Current Slow Rise preflight')


def test_fixed_slew_von_short_offline_preflight(run_script):
    result = run_script(['-FixedSlewVonShortOnly'], preflight=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.rstrip().endswith('PASS: Fixed CC Slew, VON and Short preflight')


def test_transient_offline_preflight(run_script):
    result = run_script(['-TransientOnly'], preflight=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'PASS: Software Sequence offline preflight' not in result.stdout
    assert 'PASS: identify simulate JSON' not in result.stdout
    for mode in ('cv', 'cr', 'cw'):
        assert f'PASS: set-transient-{mode}' in result.stdout


def test_input_timer_offline_preflight(run_script):
    result = run_script(['-InputTimerOnly'], preflight=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.rstrip().endswith('PASS: Input Timer preflight')


def test_trace_validation_preflight_only(run_script):
    checked = run_script(['-TraceOnly'], preflight=True)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert checked.stdout.rstrip().endswith('PASS: TRACE-only offline preflight; no VISA opened.')


@pytest.mark.parametrize('windows_powershell', [False, True] if os.name == 'nt' else [False])
def test_trigger_offline_preflight(run_script, windows_powershell):
    preflight = run_script(['-TriggerOnly'], preflight=True, windows_powershell=windows_powershell)
    assert preflight.returncode == 0, preflight.stdout + preflight.stderr
    assert preflight.stdout.rstrip().endswith('PASS: Trigger Setup preflight')


def test_readback_offline_preflight(run_script):
    preflight = run_script(['-ReadbackOnly'], preflight=True)
    assert preflight.returncode == 0, preflight.stdout + preflight.stderr
    assert preflight.stdout.rstrip().endswith('PASS: Readback preflight')


def test_sequence_focused_preflight(run_script):
    checked = run_script(["-SequenceOnly"], preflight=True)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert checked.stdout.rstrip().endswith('PASS: Software Sequence offline preflight')


def test_system_query_offline_preflight(run_script):
    preflight = run_script(['-SystemQueryOnly'], preflight=True)
    assert preflight.returncode == 0, preflight.stdout + preflight.stderr
    assert preflight.stdout.rstrip().endswith('PASS: System Query and ASRL offline preflight')
