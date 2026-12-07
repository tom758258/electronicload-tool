"""Exact standalone Contributor control scopes using the shared native operations."""

from decimal import Decimal

from . import control as c
from .errors import LoadError
from .identity import parse_identity
from .native_control import (
    FUNCTIONS, _configuration, _configure_trigger, _execute_list, _finite_list, _list_writes,
    _perform, _sequence, _serial, _trigger_snapshot, trigger_interval_write, trigger_source_write,
)
from .trigger import TRIGGER_COMMANDS, software_trigger, validate_setup
from .visa import open_request_session


def _trigger_expected_baseline(expected, trigger, function):
    if "fixed_cc_baseline_a" not in expected:
        return None
    if (function != "CC" or trigger["source"] != "HOLD"
            or c._decimal(expected["fixed_cc_baseline_a"]) != 0):
        raise LoadError("argument_error", "An explicit zero Fixed CC baseline applies only to HOLD CC.")
    return Decimal(0)


def execute_trigger(command, *, mode, resource, source, interval, transient, list_configuration,
                    expected, confirmed, stop, model_id, asrl=None):
    """Use native SCPI only in the explicitly selected standalone CLI scope."""
    transient_setup = command in c.TRANSIENT_SETUP_COMMANDS
    list_setup = command == "set-list-cc"
    needs_expected = command in {"input-on", "transient-enable", "transient-trigger", "list-trigger"}
    if mode not in {"live", "dry-run"} or command not in {
        *TRIGGER_COMMANDS, *c.TRANSIENT_SETUP_COMMANDS, "transient-enable", "transient-disable",
        "transient-trigger", "set-list-cc", "list-trigger", "list-exit", "input-on", "input-off"
    }:
        raise LoadError("argument_error", "Command/mode does not match Trigger validation.")
    if (not transient_setup and transient is not None) or (not list_setup and list_configuration is not None):
        raise LoadError("argument_error", "Dynamic setup arguments apply only to their setup command.")
    if (not needs_expected and expected is not None) or (confirmed and command != "input-on"):
        raise LoadError("argument_error", "Unexpected Trigger validation arguments.")
    if command == "input-on" and not confirmed:
        raise LoadError("confirmation_required", "Input ON requires explicit confirmation.")
    configuration = trigger = scope = fixed_baseline = None
    writes = []
    if command == "trigger-configure":
        # The contributor script supplies both fields when restoring a full snapshot.
        trigger = validate_setup(source, interval, restoring=interval is not None)
        if interval is not None:
            writes.append(trigger_interval_write(trigger["interval_s"]))
        writes.append(trigger_source_write(source))
    elif transient_setup:
        scope = command.removeprefix("set-")
        configuration = _configuration(scope, transient)
        writes = _sequence(scope, configuration, set_hold=False)
    elif list_setup:
        configuration = _finite_list(list_configuration)
        writes = _list_writes(configuration)
    elif needs_expected:
        if (not isinstance(expected, dict) or set(expected) not in (
                {"function", "configuration", "trigger"},
                {"function", "configuration", "trigger", "fixed_cc_baseline_a"})
                or not isinstance(expected["trigger"], dict)
                or set(expected["trigger"]) not in ({"source"}, {"source", "interval_s"})):
            raise LoadError("argument_error", "Supply function, complete configuration and expected Trigger Setup.")
        trigger = validate_setup(**expected["trigger"])
        function = expected["function"]
        fixed_baseline = _trigger_expected_baseline(expected, trigger, function)
        if function == "LIST" and command in {"input-on", "list-trigger"}:
            configuration = _finite_list(expected["configuration"])
        elif function in ("CC", "CV", "CR", "CW") and command != "list-trigger":
            scope = f"transient-{function.lower()}"
            configuration = _configuration(scope, expected["configuration"])
        else:
            raise LoadError("argument_error", "Function does not match the Trigger validation command.")
        if command in {"transient-trigger", "list-trigger"}:
            writes = [software_trigger(trigger["source"])]
        else:
            writes = ["INP ON" if command == "input-on" else "TRAN ON"]
    elif command in {"input-off", "transient-disable", "list-exit"}:
        writes = [{"input-off": "INP OFF", "transient-disable": "TRAN OFF",
                   "list-exit": "FUNC:MODE FIX"}[command]]
    marker = {"validation_only": True, "validation_scope": "trigger"}
    if mode == "dry-run":
        return {**marker, "command": command, "hardware_access": False,
                "planned_writes": ["SYST:REM", *writes] if writes else []}
    if command == "input-on" and trigger["source"] == "MANUAL":
        raise LoadError("unsupported_live_scope",
                        "MANUAL Trigger powered contributor LIVE is not physically validated.")
    if command == "input-off" or transient_setup:
        from . import product_control

        def operation(session):
            if command == "input-off":
                return c._turn_input_off(session)
            product_control._transient_setup_guard(session, stop)
            return _perform(session, command, scope, configuration, writes, stop,
                            trigger_scope=True, identified=True)

        return product_control._execute_native(command, resource=resource, model_id=model_id, asrl=asrl,
                                               operation=operation, marker=marker)

    with open_request_session(resource, asrl, c.open_session, model_id=model_id) as (session, runtime):
        if scope is not None or command == "transient-disable":
            result = _perform(session, command, scope or "transient-cc", configuration, [],
                              stop, trigger=trigger, trigger_scope=True, fixed_baseline=fixed_baseline)
        else:
            parse_identity(c._query(session, "*IDN?"))
            if command == "trigger-status":
                result = {**_serial(_trigger_snapshot(session)), "input_state": c._flag(session, "INP:STAT?"),
                          "state_source": "instrument_readback"}
            elif command == "trigger-configure":
                result = _configure_trigger(session, trigger, writes, stop)
            else:
                result = _execute_list(session, command, configuration, trigger, writes, stop)
        return {**result, **marker, "visa": runtime}



def _execute_led_or_slow_rise(command, *, scope, mode, resource, current, resistance,
                              range_name, vdrop, stop, asrl, model_id):
    permitted = ({"set-cc", *c.CR_COMMANDS, "cr-led-status"} if scope == "cr-led"
                 else {"set-cc", *c.SLOW_RISE_COMMANDS})
    if command not in permitted:
        raise LoadError("argument_error", "Command does not match hardware-validation scope.")
    configuration = None
    if command in {"set-cc", *c.CR_COMMANDS}:
        field = "current" if command == "set-cc" else "resistance"
        value = current if command == "set-cc" else resistance
        if (value is None or (command == "set-cc" and resistance is not None)
                or (command in c.CR_COMMANDS and current is not None)):
            raise LoadError("argument_error", "Supply only the selected mode's setup fields.")
        range_name = c.resolve_fixed_range(command, value, range_name)
        configuration = {field: str(value), "range": range_name}
        if vdrop is not None:
            configuration["vdrop"] = str(vdrop)
    elif any(value is not None for value in (current, resistance, range_name, vdrop)):
        raise LoadError("argument_error", "This command does not accept setup fields.")
    marker = {"validation_only": True, "validation_scope": scope}
    if mode == "dry-run":
        return {**marker, "command": command, "hardware_access": False,
                "expected_configuration": configuration}
    from . import product_control

    def operation(session):
        if command == "set-cc":
            return c._set_fixed_cc(session, current, range_name, stop, scope, preserve_setup_evidence=True)
        return product_control._dispatch(
            session, command, stop=stop, current=current, voltage=None, resistance=resistance,
            power=None, range_name=range_name, confirmed=False, transient=None, list_configuration=None,
            slot=None, rise_slew=None, fall_slew=None, latch=None, vdrop=vdrop,
            trigger_source=None, trigger_interval=None,
        )

    return product_control._execute_native(command, resource=resource, model_id=model_id, asrl=asrl,
                                           operation=operation, marker=marker)


def execute(command, *, scope, mode, resource, current, voltage, resistance, power,
            range_name, transient, expected, confirmed, stop, model_id, vdrop=None, asrl=None):
    if scope in ("cr-led", "current-slow-rise"):
        if (mode not in {"live", "dry-run"} or confirmed
                or any(value is not None for value in (voltage, power, transient, expected))):
            raise LoadError("argument_error", "Use the explicit validation scope with LIVE or dry-run.")
        return _execute_led_or_slow_rise(command, scope=scope, mode=mode, resource=resource,
                                         current=current, resistance=resistance, range_name=range_name,
                                         vdrop=vdrop, stop=stop, asrl=asrl, model_id=model_id)
    if not isinstance(scope, str) or scope not in FUNCTIONS or mode not in {"live", "dry-run"}:
        raise LoadError("argument_error", "Hardware validation requires an explicit scope and LIVE/dry-run.")
    setup = "set-" + scope
    permitted = {setup, "input-on", "input-off"}
    if scope.startswith("transient-"):
        permitted.update(set(c.TRANSIENT_COMMANDS) - c.TRANSIENT_SETUP_COMMANDS.keys())
    if command not in permitted:
        raise LoadError("argument_error", "Command does not match hardware-validation scope.")
    supplied = {key: value for key, value in
                {"current": current, "voltage": voltage, "resistance": resistance,
                 "power": power, "range": range_name}.items() if value is not None}
    sequence = []
    if command == setup:
        if expected is not None or (scope.startswith("transient-") and supplied):
            raise LoadError("argument_error", "Setup takes only its complete mode parameters.")
        if not scope.startswith("transient-") and transient is not None:
            raise LoadError("argument_error", "Transient parameters do not apply to Fixed validation.")
        expected = _configuration(scope, transient if scope.startswith("transient-") else supplied)
        sequence = _sequence(scope, expected)
    else:
        if supplied or transient is not None:
            raise LoadError("argument_error", "Use validation settings for the expected setup.")
        if command in {"input-on", "transient-enable", "transient-trigger"}:
            expected = _configuration(scope, expected)
        elif expected is not None:
            raise LoadError("argument_error", "This command does not take expected settings.")
    if command == "input-on" and not confirmed:
        raise LoadError("confirmation_required", "Input ON requires explicit confirmation.")
    marker = {"validation_only": True, "validation_scope": scope}
    if mode == "dry-run":
        writes = {"input-on": "INP ON", "input-off": "INP OFF",
                  "transient-enable": "TRAN ON", "transient-disable": "TRAN OFF",
                  "transient-trigger": "TRIG:IMM"}
        actions = (["RES:LED:STAT 0", *sequence] if sequence and scope == "cr" else sequence)
        actions = actions or ([writes[command]] if command in writes else [])
        return {**marker, "command": command, "hardware_access": False,
                "planned_writes": ["SYST:REM", *actions] if actions else [],
                "expected_configuration": _serial(expected) if expected else None}
    from . import product_control

    def operation(session):
        if command == setup and scope in {"cv", "cw"}:
            verified = product_control._fixed_setup(session, command, expected, stop)
            return {key: verified[key] for key in ("input_state", "enabled", "function_mode", "function",
                                                   "configuration", "configuration_source")}
        if command == setup and scope == "cr":
            verified = c._cr_setup(session, expected["resistance"], expected["range"], None, stop,
                                   preserve_setup_evidence=True)
            return {"input_state": verified["input_state"], "enabled": False,
                    "function_mode": verified["function_mode"], "function": verified["function"],
                    "configuration": _serial(expected), "configuration_source": "instrument_readback"}
        if command == "input-on" and not scope.startswith("transient-"):
            return product_control._input_on(session, confirmed, stop, expected_scope=scope, expected=expected)
        # The original plain Transient trial specifically uses HOLD; retain that
        # expectation while sharing the powered operation and Timer interlock.
        trigger = None
        if scope.startswith("transient-") and command in {setup, "input-on", "transient-enable", "transient-trigger"}:
            if command == setup:
                product_control._transient_setup_guard(session, stop)
            else:
                product_control._timer_off(session)
                trigger = {"source": "HOLD"}
        return _perform(session, command, scope, expected, sequence, stop, identified=True,
                        trigger=trigger, trigger_scope=trigger is not None)

    return product_control._execute_native(command, resource=resource, model_id=model_id, asrl=asrl,
                                           operation=operation, marker=marker)
