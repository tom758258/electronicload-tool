"""Time-bounded Input Timer and Protection observations for the validation runner."""

from time import monotonic_ns, sleep

from electronicload_tool_core import control, native_control as native, protection
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID, parse_identity
from electronicload_tool_core.readonly import BASIC_MEASUREMENTS, QUERIES
from electronicload_tool_core.visa import VALIDATION_QUERY_BUDGET_S, open_request_session, validate_request_connection


_HARDWARE_POWER_TRIALS = ("hardware-power-baseline", "hardware-power")


def observe_input_timer(expected, *, mode="live", resource=None, backend="system", model_id=MODEL_ID,
                        stop=None, asrl=None):
    if model_id != MODEL_ID:
        raise LoadError("unsupported_model", "The requested profile is not registered.")
    if mode not in {"live", "dry-run"}:
        raise LoadError("argument_error", "Command/mode does not match Input Timer validation.")
    validate_request_connection(resource, backend, mode=mode, asrl=asrl, allowed=True)
    fields = {"seconds"} if mode == "dry-run" else {"seconds", "on_write_started_ns", "on_confirmed_ns"}
    if not isinstance(expected, dict) or set(expected) != fields:
        raise LoadError("argument_error", "Supply the bounded Timer observation settings.")
    seconds = control.validate_input_timer(expected["seconds"])
    marker = {"validation_only": True, "validation_scope": "input-timer"}
    if mode == "dry-run":
        return {**marker, "command": "input-timer-status", "hardware_access": False,
                "planned_writes": [], "expected_configuration": expected,
                "queries": ["*IDN?", *native.INPUT_TIMER_READBACK_QUERIES]}

    start, confirmed_at = expected["on_write_started_ns"], expected["on_confirmed_ns"]
    now = monotonic_ns()
    if (seconds != 5 or type(start) is not int or type(confirmed_at) is not int
            or not 0 < start <= confirmed_at <= now or now >= start + 6 * 10**9):
        raise LoadError("argument_error", "A current five-second Timer observation window is required.")
    deadline_ns = start + (seconds + 1) * 10**9
    with open_request_session(resource, asrl, control.open_session, model_id=model_id) as (session, runtime):
        parse_identity(control._query(session, "*IDN?"))
        result = _observe_input_timer(session, seconds, deadline_ns, stop)
        return {**result, **marker, "visa": runtime}


def _observe_input_timer(session, seconds, deadline_ns, stop):
    """Collect the first OFF in one identified, read-only VISA session."""
    observations = []
    # Do not start an entire snapshot when even its configured delays cannot
    # fit. The existing runner deadline also bounds a blocked VISA exchange.
    minimum_ns = int(3 * getattr(session, "query_delay", VALIDATION_QUERY_BUDGET_S) * 10**9)
    while deadline_ns - monotonic_ns() > minimum_ns:
        native._stopping(stop)
        status = native.input_timer_snapshot(session, timing=True)
        observations.append(status)
        if (status["input_state"] == "OFF" or not status["enabled"]
                or status["seconds"] != seconds):
            break
        remaining_ns = deadline_ns - monotonic_ns()
        if remaining_ns <= minimum_ns:
            break
        sleep(min(0.05, (remaining_ns - minimum_ns) / 1e9))
    if not observations:
        raise LoadError("timer_expiry_unconfirmed", "No time remains for the Timer observation.", 3)
    return {**observations[-1], "timer_observations": observations}


def _measure(session, *quantities):
    return {field: control._number(session, query)
            for field, query in (BASIC_MEASUREMENTS[quantity] for quantity in quantities)}


def _observe_protection_trial(session, trial):
    # Capture the available stimulus before the software trip delay expires.
    sample = {}
    hardware_power = trial in _HARDWARE_POWER_TRIALS
    if not hardware_power:
        sample = _measure(session, "voltage", "current")
        sample["power_w"] = sample["voltage_v"] * sample["current_a"]
    # The runner bounds the complete process, including queries and explicit OFF.
    sleep(2)
    result = {"input_state": control._flag(session, QUERIES["input-state"][1]),
              "condition": protection._condition(session), **sample}
    if hardware_power:
        result.update(_measure(session, "voltage", "current", "power"))
        result["calculated_power_w"] = result["voltage_v"] * result["current_a"]
    return result


def execute_protection_trial(trial, **options):
    return protection.execute_trial(trial, observe=_observe_protection_trial, **options)
