"""IT8812C native operations shared by Product and Contributor execution.

IT8800 Programming Guide V2.1 (printed pp.40,46,48,50-58):
https://assets.testequity.com/te1/Documents/pdf/itech/ITECH_IT8800-Programming-Guide-EN.pdf
Physical Transient uses FIX + TRAN, not the simulator's internal TRAN mode.
Range responses must match these candidate semantics before any Input ON.
No automatic retries, rollback, Input OFF, local switch or error-queue reads.
"""

from datetime import datetime, timezone
from decimal import Decimal, localcontext
from time import monotonic_ns, sleep

from . import control as c, readback
from .errors import LoadError
from .identity import parse_identity
from .readback import TRANSIENT_LEVEL_QUERIES, fixed_slew_status, transient_mode, transient_values
from .simulator import ControlSimulator
from .visa import VALIDATION_QUERY_BUDGET_S, open_request_session
from .trigger import (TRIGGER_INTERVAL_QUERY,
                      TRIGGER_SOURCE_QUERY, read_source,
                      software_trigger, validate_interval)


FUNCTIONS = {"cv": ("VOLT", "VOLTAGE"), "cr": ("RES", "RESISTANCE"),
             "cw": ("POW", "POWER"), "transient-cc": ("CURR", "CURRENT"),
             "transient-cv": ("VOLT", "VOLTAGE"), "transient-cr": ("RES", "RESISTANCE"),
             "transient-cw": ("POW", "POWER")}
MODES = {"continuous": "CONT", "pulse": "PULS", "toggle": "TOGG"}
_FIXED = {"FIX", "FIXED"}
_CURRENT = {"CURR", "CURRENT"}


def _input_timer_snapshot(session, *, timing=False):
    # IT8800 Programming Guide V2.1 printed pp.45–46, including IT8812C.
    # DELay's command-syntax line omits :DELay; its example and query include it.
    value = _number(session, "INP:TIM:DEL?")
    if value != value.to_integral_value() or not c.INPUT_TIMER_LIMITS[0] <= value <= c.INPUT_TIMER_LIMITS[1]:
        raise LoadError("invalid_response", "Invalid Input Timer seconds readback.", 3)
    enabled = c._flag(session, "INP:TIM?") == "ON"
    query_started = monotonic_ns() if timing else None
    state = c._flag(session, "INP:STAT?")
    result = {"seconds": int(value), "enabled": enabled, "input_state": state,
              "state_source": "instrument_readback"}
    if timing:
        result["timer_timing"] = {"query_started_ns": query_started,
                                  "query_completed_ns": monotonic_ns()}
    return result


def _observe_input_timer(session, expected, stop):
    """Collect the first OFF in one identified, read-only VISA session."""
    deadline_ns = expected["on_write_started_ns"] + (expected["seconds"] + 1) * 10**9
    observations = []
    # Do not start an entire snapshot when even its configured delays cannot
    # fit. The existing runner deadline also bounds a blocked VISA exchange.
    minimum_ns = int(3 * getattr(session, "query_delay", VALIDATION_QUERY_BUDGET_S) * 10**9)
    while deadline_ns - monotonic_ns() > minimum_ns:
        _stopping(stop)
        status = _input_timer_snapshot(session, timing=True)
        observations.append(status)
        if (status["input_state"] == "OFF" or not status["enabled"]
                or status["seconds"] != expected["seconds"]):
            break
        remaining_ns = deadline_ns - monotonic_ns()
        if remaining_ns <= minimum_ns:
            break
        sleep(min(0.05, (remaining_ns - minimum_ns) / 1e9))
    if not observations:
        raise LoadError("timer_expiry_unconfirmed", "No time remains for the Timer observation.", 3)
    return {**observations[-1], "timer_observations": observations}


def execute_input_timer(command, *, mode, resource, seconds, current, range_name,
                        expected, confirmed, stop, model_id, asrl=None, on_write_started=None, product=False):
    """Use the validated native Timer path; observation remains Contributor-only."""
    if mode not in {"live", "dry-run"} or command not in {*c.INPUT_TIMER_COMMANDS,
                                                           "input-on", "input-off"}:
        raise LoadError("argument_error", "Command/mode does not match Input Timer validation.")
    if product and (command not in c.INPUT_TIMER_COMMANDS or expected is not None):
        raise LoadError("argument_error", "Product Timer accepts settings and status only.")
    if current is not None or range_name is not None:
        raise LoadError("argument_error", "Use expected validation settings for Timer Input ON.")
    if command == "set-input-timer":
        seconds = c.validate_input_timer(seconds)
    if command == "input-on":
        if not confirmed:
            raise LoadError("confirmation_required", "Input ON requires explicit confirmation.")
        if not isinstance(expected, dict) or set(expected) != {"current", "range", "seconds"}:
            raise LoadError("argument_error", "Timer Input ON requires current, range and seconds.")
        selected = c.resolve_fixed_range("set-cc", expected["current"], expected["range"])
        expected = {"current": c.validate_current(expected["current"], selected),
                    "range": selected, "seconds": c.validate_input_timer(expected["seconds"])}
    elif command == "input-timer-status" and expected is not None:
        fields = {"seconds"} if mode == "dry-run" else {"seconds", "on_write_started_ns", "on_confirmed_ns"}
        if confirmed or not isinstance(expected, dict) or set(expected) != fields:
            raise LoadError("argument_error", "Supply the bounded Timer observation settings.")
        c.validate_input_timer(expected["seconds"])
        if mode == "live":
            start, confirmed_at = expected["on_write_started_ns"], expected["on_confirmed_ns"]
            now = monotonic_ns()
            if (expected["seconds"] != 5 or type(start) is not int or type(confirmed_at) is not int
                    or not 0 < start <= confirmed_at <= now or now >= start + 6 * 10**9):
                raise LoadError("argument_error", "A current five-second Timer observation window is required.")
    elif expected is not None or confirmed:
        raise LoadError("argument_error", "Expected settings/confirmation apply only to Input ON or bounded Timer status.")
    writes = {"set-input-timer": f"INP:TIM:DEL {seconds}",
              "input-timer-enable": "INP:TIM 1", "input-timer-disable": "INP:TIM 0",
              "input-on": "INP ON", "input-off": "INP OFF"}
    marker = {} if product else {"validation_only": True, "validation_scope": "input-timer"}
    if mode == "dry-run":
        return {**marker, "command": command, "hardware_access": False,
                "planned_writes": ["SYST:REM", writes[command]] if command in writes else [],
                "expected_configuration": _serial(expected) if expected else None,
                **({"queries": ["*IDN?", "INP:TIM:DEL?", "INP:TIM?", "INP:STAT?"]}
                   if command == "input-timer-status" and expected is not None else {})}

    if command == "input-off":
        from . import product_control

        return product_control._execute_native(command, resource=resource, model_id=model_id, asrl=asrl,
                                               operation=c._turn_input_off, marker=marker)

    def guard(session):
        _stopping(stop)
        c._input_off(session)
        if command != "input-timer-disable":
            settings = c._settings(session)
            c._check_settings(session, settings)
            if (c._flag(session, "TRAN?") != "OFF"
                    or c._flag(session, "INP:SHOR:STAT?") != "OFF"):
                raise LoadError("unsafe_mode", "Timer validation requires Fixed CC, Short/Transient OFF.")
            if command == "input-on":
                timer = _input_timer_snapshot(session)
                if (timer["input_state"] != "OFF" or not timer["enabled"]
                        or timer["seconds"] != expected["seconds"]
                        or settings["range"] != expected["range"]
                        or Decimal(str(settings["current_a"])) != expected["current"]):
                    raise LoadError("readback_mismatch", "Timer/CC differs from authorized settings.", 3)
        _stopping(stop)

    phase = "open"
    completed = []
    pending = None
    result = None
    try:
        with open_request_session(resource, asrl, c.open_session, model_id=model_id) as (session, runtime):
            phase = "identity"
            parse_identity(c._query(session, "*IDN?"))
            phase = "execution"
            if command == "input-timer-status":
                result = (_observe_input_timer(session, expected, stop) if expected is not None
                          else _input_timer_snapshot(session, timing=True))
            else:
                guard(session)
                pending = "SYST:REM"
                c._write(session, pending)
                completed.append(pending)
                pending = None
                guard(session)
                _stopping(stop)
                if command == "input-on":
                    try:
                        on_started = monotonic_ns()
                        # Notify the validation runner before the VISA call can block.
                        if on_write_started is not None:
                            on_write_started(on_started)
                        c._write(session, writes[command])
                        if not c._confirm_input_state(session, "ON"):
                            raise LoadError("input_on_not_confirmed", "Input ON was not confirmed.", 3)
                    except LoadError as exc:
                        exc.details.update(input_state="UNKNOWN", input_on_attempted=True)
                        raise
                    result = {"input_state": "ON", "timer_timing": {
                        "on_write_started_ns": on_started, "on_confirmed_ns": monotonic_ns()}}
                else:
                    pending = writes[command]
                    c._write(session, pending)
                    completed.append(pending)
                    pending = None
                    phase = "readback"
                    result = _input_timer_snapshot(session)
                    expected_setting = ({"seconds": seconds} if command == "set-input-timer"
                                        else {"enabled": command == "input-timer-enable"})
                    if any(result[key] != value for key, value in expected_setting.items()):
                        raise LoadError("readback_mismatch", "Timer readback did not match.", 3,
                                        expected=expected_setting, observed=result,
                                        input_state=result["input_state"])
                    c._input_off(session)
                    if result["input_state"] != "OFF":
                        raise LoadError("unsafe_input_state", "Timer readback observed unexpected Input ON.", 3,
                                        input_state="OFF", observed_input_state=result["input_state"])
            phase = "cleanup"
            return {**result, **marker, "visa": runtime}
    except LoadError as exc:
        if command in c.INPUT_TIMER_COMMANDS and expected is None:
            exc.details.setdefault("phase", phase)
            if exc.code == "input_not_off":
                exc.details.setdefault("input_state", "ON")
            if command != "input-timer-status":
                exc.details["completed_steps"] = completed
                if pending is not None:
                    exc.details["attempted_write"] = pending
            if result is not None:
                if phase == "cleanup":
                    exc.details.setdefault("input_state", result["input_state"])
                if phase in {"cleanup", "readback"}:
                    exc.details["previous_readback"] = result
        raise


def _configuration(scope, settings):
    if not isinstance(settings, dict):
        raise LoadError("argument_error", "Supply the complete expected validation settings.")
    if scope.startswith("transient-"):
        return c.validate_transient("set-" + scope, settings)
    field, validator = {"cv": ("voltage", c.validate_voltage),
                        "cr": ("resistance", c.validate_resistance),
                        "cw": ("power", c.validate_power)}[scope]
    required = {field} if scope == "cw" else {field, "range"}
    if set(settings) != required:
        raise LoadError("argument_error", "Supply exactly the selected scope's setup fields.")
    if scope != "cw" and not isinstance(settings["range"], str):
        raise LoadError("invalid_range", "Range must be auto, low or high.")
    if scope != "cw":
        settings = {**settings, "range": c.resolve_fixed_range(
            "set-" + scope, settings[field], settings["range"])}
    with localcontext() as context:
        context.prec = max(28, len(str(settings[field])) + 8)
        value = (validator(settings[field]) if scope == "cw"
                 else validator(settings[field], settings["range"]))
    return {**settings, field: value}


def _number(session, query):
    raw = c._query(session, query)
    if not c.NUMBER.fullmatch(raw):
        raise LoadError("invalid_response", "Invalid validation numeric readback.", 3, query=query)
    value = Decimal(raw)
    if not value.is_finite():
        raise LoadError("invalid_response", "Nonfinite validation readback.", 3, query=query)
    return value


def _serial(settings):
    return {key: str(value) if isinstance(value, Decimal) else value
            for key, value in settings.items()}


def _snapshot(session, scope, *, require_hold=True):
    fixed = c._query(session, "FUNC:MODE?").upper()
    function = c._query(session, "FUNC?").upper()
    if fixed not in {"FIX", "FIXED"} or function not in FUNCTIONS[scope]:
        raise LoadError("unsafe_mode", "Physical mode does not match validation scope.")
    enabled = c._flag(session, "TRAN?") == "ON"
    if c._flag(session, "INP:SHOR:STAT?") != "OFF":
        raise LoadError("unsafe_mode", "Short must be OFF.")
    if not scope.startswith("transient-") and enabled:
        raise LoadError("unsafe_mode", "Fixed validation requires Transient OFF.")
    if scope == "cv":
        raw_range = _number(session, "VOLT:RANG?")
        if raw_range not in (Decimal(18), Decimal(120)):
            raise LoadError("invalid_range_readback", "Unrecognized physical CV range.", 3,
                            range_readback_v=str(raw_range))
        if c._flag(session, "VOLT:RANG:AUTO?") != "OFF":
            raise LoadError("readback_mismatch", "CV automatic range must be disabled.", 3)
        settings = {"range": "low" if raw_range == 18 else "high",
                    "voltage": _number(session, "VOLT?")}
    elif scope == "cr":
        if c._flag(session, c.LED_QUERY) != "OFF":
            raise LoadError("unsafe_mode", "Plain CR validation requires confirmed LED OFF.")
        raw_range = _number(session, "RES:RANG?")
        if raw_range not in (Decimal(10), Decimal(7500)):
            raise LoadError("invalid_range_readback", "Unrecognized physical CR range.", 3,
                            range_readback_ohm=str(raw_range))
        settings = {"range": "low" if raw_range == 10 else "high",
                    "resistance": _number(session, "RES?")}
    elif scope == "cw":
        settings = {"power": _number(session, "POW?")}
    else:
        prefix = FUNCTIONS[scope][0]
        settings = {"transient_mode": transient_mode(session, prefix)}
        if scope == "transient-cc":
            settings["range"] = c._range_name(c._number(session, "CURR:RANG?"))
        elif scope in {"transient-cv", "transient-cr"}:
            low, high = (Decimal(18), Decimal(120)) if scope == "transient-cv" else (Decimal(10), Decimal(7500))
            raw_range = _number(session, f"{prefix}:RANG?")
            if raw_range not in (low, high):
                raise LoadError("invalid_range_readback", "Unrecognized physical Transient range.", 3)
            settings["range"] = "low" if raw_range == low else "high"
            if scope == "transient-cv" and c._flag(session, "VOLT:RANG:AUTO?") != "OFF":
                raise LoadError("readback_mismatch", "CV automatic range must be disabled.", 3)
        settings.update(transient_values(session, prefix, settings["transient_mode"]))
        if require_hold and c._query(session, TRIGGER_SOURCE_QUERY).upper() != "HOLD":
            raise LoadError("unsafe_trigger_source", "Validation requires software-only HOLD source.")
    validated = _configuration(scope, settings)
    return {"input_state": c._flag(session, "INP:STAT?"), "enabled": enabled,
            "function_mode": fixed, "function": function,
            "configuration": _serial(validated), "configuration_source": "instrument_readback"}


def _match(snapshot, expected):
    # Decimal comparison tolerates only representation differences, never rounding.
    observed = snapshot["configuration"]
    if any((Decimal(observed[key]) != value if isinstance(value, Decimal)
            else observed[key] != value) for key, value in expected.items()):
        raise LoadError("readback_mismatch", "Settings differ from the authorized validation setup.",
                        3, expected=_serial(expected), observed=observed)


def _stopping(stop):
    if stop is not None and stop.is_set():
        raise LoadError("stopping", "Validation mutation blocked by Stop.")


def _setup_guard(session, stop, *, on_input_state=None):
    _stopping(stop)
    c._input_off(session, on_input_state=on_input_state)
    if c._flag(session, "TRAN?") != "OFF" or c._flag(session, "INP:SHOR:STAT?") != "OFF":
        raise LoadError("unsafe_mode", "Setup requires Transient and Short OFF.")


def _sequence(scope, settings, *, set_hold=True):
    sequence = ["FUNC:MODE FIX", f"FUNC {FUNCTIONS[scope][0]}"]
    if scope == "cv":
        ceiling = c.CV_RANGE_LIMITS[settings["range"]]
        sequence += ["VOLT:RANG:AUTO OFF", f"VOLT:RANG {ceiling}",
                     f"VOLT {settings['voltage']:f}"]
    elif scope == "cr":
        return list(c._cr_sequence(settings["resistance"], settings["range"]))
    elif scope == "cw":
        sequence += [f"POW {settings['power']:f}"]
    else:
        prefix = FUNCTIONS[scope][0]
        if scope == "transient-cc":
            selector = f"{max(settings['level_a'], settings['level_b']):f}"
            sequence += [f"CURR:RANG {'MAX' if settings['range'] == 'high' else selector}"]
        elif scope == "transient-cv":
            sequence += ["VOLT:RANG:AUTO OFF", f"VOLT:RANG {c.CV_RANGE_LIMITS[settings['range']]}"]
        elif scope == "transient-cr":
            sequence += [f"RES:RANG {c.CR_RANGE_LIMITS[settings['range']][1]}"]
        sequence += [f"{prefix}:TRAN:MODE {MODES[settings['transient_mode']]}"]
        queries = (TRANSIENT_LEVEL_QUERIES if scope == "transient-cc" else
                   {"level_a": f"{prefix}:TRAN:ALEV", "level_b": f"{prefix}:TRAN:BLEV"})
        sequence += [f"{query} {settings[field]:f}" for field, query in queries.items()]
        if settings["transient_mode"] == "continuous":
            sequence += [f"{prefix}:TRAN:AWID {settings['width_a']:f}",
                         f"{prefix}:TRAN:BWID {settings['width_b']:f}"]
        elif settings["transient_mode"] == "pulse":
            sequence += [f"{prefix}:TRAN:AWID {settings['pulse_width']:f}"]
        if set_hold:
            sequence += ["TRIG:SOUR HOLD"]
    return sequence


def _perform(session, command, scope, expected, sequence, stop, *, trigger=None, trigger_scope=False,
             fixed_baseline=None, identified=False, preserve_setup_evidence=True, setup_completed_steps=None):
    if not identified:
        parse_identity(c._query(session, "*IDN?"))
    if command == "input-off":
        # Reuse the established explicit OFF and bounded confirmation path.
        return c._turn_input_off(session)
    if command == "transient-status":
        return _snapshot(session, scope, require_hold=not trigger_scope)
    _stopping(stop)
    if sequence:
        completed = [] if setup_completed_steps is None else setup_completed_steps
        pending = None
        snapshot = None
        final_input_states = []
        readback_started = False
        try:
            _setup_guard(session, stop)
            c._check_mode_change(session, force_led_off=scope == "cr")
            c._mutation_off(session, stop)
            pending = "SYST:REM"
            c._write(session, pending)
            completed.append(pending)
            pending = None
            _setup_guard(session, stop)
            led_off = c._check_mode_change(session, force_led_off=scope == "cr")
            c._leave_cr_led(session, led_off, stop, preserve_setup_evidence=preserve_setup_evidence)
            if led_off:
                completed.append("led_off")
            for write in sequence:
                _setup_guard(session, stop)
                _stopping(stop)
                pending = write
                c._write(session, write)
                completed.append(write)
                pending = None
            readback_started = True
            snapshot = _snapshot(session, scope, require_hold=not trigger_scope)
            _match(snapshot, expected)
            _setup_guard(session, stop, on_input_state=final_input_states.append if preserve_setup_evidence else None)
            return snapshot
        except LoadError as exc:
            if preserve_setup_evidence:
                completed.extend(exc.details.get("completed_steps", []))
                if pending is not None:
                    exc.details.setdefault("attempted_write", pending)
            exc.details["completed_steps"] = completed
            if preserve_setup_evidence and readback_started:
                exc.details.setdefault("phase", "readback")
            if preserve_setup_evidence and snapshot is not None:
                exc.details["previous_readback"] = snapshot
                exc.details["observed_input_state"] = snapshot["input_state"]
                if final_input_states:
                    exc.details.setdefault("input_state", final_input_states[-1])
                elif exc.code == "readback_mismatch":
                    # The final guard was not reached; this is the snapshot observation.
                    exc.details.setdefault("input_state", snapshot["input_state"])
            raise

    def check():
        _stopping(stop)
        if command == "transient-disable":
            c._input_off(session)
            return None
        result = _snapshot(session, scope, require_hold=not trigger_scope)
        _match(result, expected)
        if trigger is not None:
            _check_trigger(session, trigger)
            if fixed_baseline is not None and _number(session, "CURR?") != fixed_baseline:
                raise LoadError("readback_mismatch", "HOLD Fixed CC baseline differs from the authorized zero.", 3)
            if c._flag(session, "INP:TIM?") != "OFF":
                raise LoadError("input_timer_enabled", "Disable Input Timer before Trigger validation.")
        wanted_input = "ON" if command == "transient-trigger" else "OFF"
        if result["input_state"] != wanted_input:
            raise LoadError("unsafe_input_state", f"Validation requires Input {wanted_input}.")
        wanted_enabled = scope.startswith("transient-") and command != "transient-enable"
        if result["enabled"] != wanted_enabled:
            raise LoadError("unsafe_mode", "Transient enable state does not match the operation.")
        _stopping(stop)
        return result

    enabling_transient = command == "transient-enable"
    completed = []
    try:
        check()
        if enabling_transient:
            c._check_mode_change(session)
            c._mutation_off(session, stop)
        c._write(session, "SYST:REM")
        completed.append("SYST:REM")
        snapshot = check()
        if enabling_transient:
            led_off = c._check_mode_change(session)
            c._leave_cr_led(session, led_off, stop)
            if led_off:
                completed.append("led_off")
            c._mutation_off(session, stop)
        _stopping(stop)
    except LoadError as exc:
        if enabling_transient:
            exc.details["completed_steps"] = completed
        raise
    if command == "input-on":
        if trigger_scope:
            c._mutation_off(session, stop)
        try:
            c._write(session, "INP ON")
            if not c._confirm_input_state(session, "ON"):
                raise LoadError("input_on_not_confirmed", "Input ON was not confirmed.", 3)
        except LoadError as exc:
            exc.details.update(input_state="UNKNOWN", input_on_attempted=True)
            raise
        return {**snapshot, "input_state": "ON"}
    if command == "transient-trigger":
        if trigger_scope:
            _require_trigger_input_on(session, stop, "Transient")
        c._write(session, software_trigger(trigger["source"]) if trigger else "TRIG:IMM")
        return {**snapshot, "trigger_dispatched_at_utc": datetime.now(timezone.utc).isoformat(),
                "waveform_completion_known": False}
    c._write(session, "TRAN ON" if enabling_transient else "TRAN OFF")
    if (c._flag(session, "TRAN?") == "ON") != enabling_transient:
        raise LoadError("readback_mismatch", "Transient enable readback did not match.", 3)
    c._input_off(session)
    return {"input_state": "OFF", "enabled": enabling_transient,
            **({"configuration": snapshot["configuration"]} if snapshot else {})}


def _trigger_snapshot(session):
    source = read_source(c._query(session, TRIGGER_SOURCE_QUERY))
    return {"source": source, "interval_s": _trigger_interval(session)}


def _trigger_interval(session):
    interval = _number(session, TRIGGER_INTERVAL_QUERY)
    try:
        validate_interval(interval)
    except LoadError as exc:
        raise LoadError("invalid_response", "Trigger Timer readback is outside its documented bounds.", 3) from exc
    return interval


def _check_trigger(session, expected):
    actual = _trigger_snapshot(session)
    if any(actual[key] != value for key, value in expected.items()):
        raise LoadError("readback_mismatch", "Trigger Setup differs from the requested settings.", 3)
    return actual


def _configure_trigger(session, settings, writes, stop):
    readbacks = {"source": "UNCONFIRMED", "interval_s": "UNCONFIRMED"}
    try:
        c._mutation_off(session, stop)
        expected = {**_trigger_snapshot(session), **settings}
        c._mutation_off(session, stop)
        c._write(session, "SYST:REM")
        for write in writes:
            c._mutation_off(session, stop)
            writing_interval = write.startswith("TRIG:TIM ")
            if not writing_interval:
                # A Source write invalidates the earlier Timer readback.
                readbacks["interval_s"] = "UNCONFIRMED"
            c._write(session, write)
            if writing_interval:
                if _trigger_interval(session) != expected["interval_s"]:
                    readbacks["interval_s"] = "MISMATCH"
                    raise LoadError("readback_mismatch", "Trigger Timer did not match.", 3)
                readbacks["interval_s"] = "CONFIRMED"
        interval = _trigger_interval(session)
        readbacks["interval_s"] = "CONFIRMED" if interval == expected["interval_s"] else "MISMATCH"
        source = read_source(c._query(session, TRIGGER_SOURCE_QUERY))
        readbacks["source"] = "CONFIRMED" if source == expected["source"] else "MISMATCH"
        if "MISMATCH" in readbacks.values():
            raise LoadError("readback_mismatch", "Trigger Setup differs from the requested settings.", 3)
        c._input_off(session)
        return {"source": source, "interval_s": str(interval), "input_state": "OFF",
                "state_source": "instrument_readback"}
    except LoadError as exc:
        exc.details["trigger_readbacks"] = readbacks
        raise


def _require_trigger_input_on(session, stop, function):
    if c._flag(session, "INP:STAT?") != "ON":
        raise LoadError("input_not_on", f"{function} trigger requires Input ON.")
    _stopping(stop)


def list_width_write(index, width):
    return f"LIST:WID {index},{width:f}"


def list_slot_write(command, slot):
    c.validate_list_slot(slot)
    stem = {"list-save": "LIST:SAV", "list-recall": "LIST:RCL"}[command]
    return f"{stem} {slot}"


def short_write(enabled):
    return f"INP:SHOR {int(enabled)}"


def list_program_writes(configuration):
    ceiling = c.RANGE_LIMITS[configuration["range"]]
    steps = configuration["steps"]
    writes = [f"LIST:RANG {ceiling:g}",
              f"LIST:COUN {configuration['repeat_count']}", f"LIST:STEP {len(steps)}"]
    for index, step in enumerate(steps, 1):
        writes.extend([f"LIST:LEV {index},{step['current_a']:f}",
                       f"LIST:SLEW {index},{step['slew_a_per_us']:f}",
                       list_width_write(index, step["width_s"])])
    return writes


def _list_writes(configuration):
    # Use a known zero fixed-current setting before selecting and arming LIST.
    return ["FUNC:MODE FIX", "FUNC CURR", "CURR 0", *list_program_writes(configuration), "FUNC:MODE LIST"]


def _list_snapshot(session, configuration):
    mode, function = c._load_mode(session)
    if mode != "LIST" or function not in FUNCTIONS["transient-cc"]:
        raise LoadError("unsafe_mode", "Trigger validation requires selected CC LIST.")
    checks = {"CURR?": Decimal(0), "LIST:RANG?": Decimal(str(c.RANGE_LIMITS[configuration["range"]])),
              "LIST:COUN?": configuration["repeat_count"],
              "LIST:STEP?": len(configuration["steps"])}
    for index, step in enumerate(configuration["steps"], 1):
        checks.update({f"LIST:LEV? {index}": step["current_a"],
                       f"LIST:SLEW? {index}": step["slew_a_per_us"],
                       f"LIST:WID? {index}": step["width_s"]})
    for query, value in checks.items():
        details = {"query": query, "list_selected": True, "expected": str(value)}
        if " " in query:
            details["step"] = int(query.rsplit(" ", 1)[1])
        try:
            observed = _number(session, query)
        except LoadError as exc:
            if exc.code == "invalid_response":
                exc.details.update(details, parse_failure=True)
            raise
        if observed != value:
            raise LoadError("readback_mismatch", "Physical LIST differs from the authorized settings.", 3,
                            **details, observed=str(observed))
    return {"function_mode": mode, "function": function,
            "configuration": {**configuration, "steps": [_serial(step) for step in configuration["steps"]]}}


def _execute_list(session, command, configuration, trigger, writes, stop):
    def guard():
        _stopping(stop)
        if command == "list-trigger":
            _require_trigger_input_on(session, stop, "LIST")
            if c._flag(session, "TRAN?") != "OFF" or c._flag(session, "INP:SHOR:STAT?") != "OFF":
                raise LoadError("unsafe_mode", "LIST trigger requires Transient and Short OFF.")
        else:
            _setup_guard(session, stop)
        if command != "list-exit" and c._flag(session, "INP:TIM?") != "OFF":
            raise LoadError("input_timer_enabled", "Disable Input Timer before LIST validation.")
        if trigger is not None:
            _check_trigger(session, trigger)
        if command == "list-exit":
            mode, function = c._load_mode(session)
            if mode != "LIST" or function not in FUNCTIONS["transient-cc"]:
                raise LoadError("unsafe_mode", "Only selected CC LIST can be exited.")
        return _list_snapshot(session, configuration) if trigger is not None else {}

    guard()
    if command == "set-list-cc":
        c._check_mode_change(session)
    if command == "list-trigger":
        _require_trigger_input_on(session, stop, "LIST")
    else:
        c._mutation_off(session, stop)
    c._write(session, "SYST:REM")
    result = guard()
    if command == "set-list-cc":
        c._leave_cr_led(session, c._check_mode_change(session), stop)
        for write in writes:
            _setup_guard(session, stop)
            c._mutation_off(session, stop)
            c._write(session, write)
        result = _list_snapshot(session, configuration)
    elif command == "input-on":
        c._mutation_off(session, stop)
        try:
            c._write(session, "INP ON")
            if not c._confirm_input_state(session, "ON"):
                raise LoadError("input_on_not_confirmed", "LIST Input ON was not confirmed.", 3)
        except LoadError as exc:
            exc.details.update(input_state="UNKNOWN", input_on_attempted=True)
            raise
        return {**result, "input_state": "ON"}
    elif command == "list-trigger":
        _require_trigger_input_on(session, stop, "LIST")
        c._write(session, software_trigger(trigger["source"]))
        return {**result, "input_state": "ON",
                "trigger_dispatched_at_utc": datetime.now(timezone.utc).isoformat(),
                "waveform_completion_known": False}
    else:
        c._mutation_off(session, stop)
        c._write(session, "FUNC:MODE FIX")
        if c._query(session, "FUNC:MODE?").upper() not in {"FIX", "FIXED"}:
            raise LoadError("readback_mismatch", "Fixed mode was not confirmed after LIST exit.", 3)
    c._input_off(session)
    return {**result, "input_state": "OFF"}


def _finite_list(configuration):
    settings = c.validate_list_cc(configuration)
    if c.list_repeat_is_infinite(settings["repeat_count"]):
        raise LoadError("argument_error", "Trigger validation requires finite LIST repeats.")
    return settings


def sequence_fixed_setup(session, action, settings, stop, *, on_remote_attempt, on_input_state):
    """Apply the authorized Fixed setup without changing other instrument settings."""
    scope = action.removeprefix("set-")
    simulated = isinstance(session, ControlSimulator)

    def guard():
        c._fixed_setup_guard(session, stop, fixed_only=True, on_input_state=on_input_state)
        if (c._check_mode_change(session)
                or ((simulated or scope == "cr") and c._flag(session, c.LED_QUERY) != "OFF")):
            raise LoadError("cr_led_enabled", "Disable CR-LED before Sequence setup.")

    if scope == "cc":
        if simulated and c._flag(session, c.LED_QUERY) != "OFF":
            raise LoadError("cr_led_enabled", "Disable CR-LED before Sequence setup.")
        c._set_fixed_cc(session, settings["current"], settings["range"], stop,
                        "sequence",
                        on_remote_attempt=on_remote_attempt, on_input_state=on_input_state)
        if simulated and "rise_slew" in settings:
            slew = c.validate_fixed_cc_slew(settings["range"], settings["rise_slew"], settings["fall_slew"])
            c._set_simulated_fixed_cc_slew(session, slew)
    else:
        guard()
        c._mutation_off(session, stop, on_input_state=on_input_state)
        on_remote_attempt()
        c._write(session, "SYST:REM")
        guard()
        if simulated:
            c._mutation_off(session, stop, on_input_state=on_input_state)
            if scope == "cv":
                session.configure_cv(settings["voltage"], settings["range"])
            elif scope == "cr":
                session.configure_cr(settings["resistance"], settings["range"])
            else:
                session.configure_cw(settings["power"])
        else:
            for write in _sequence(scope, settings):
                c._fixed_setup_guard(session, stop, fixed_only=True, on_input_state=on_input_state)
                if write.startswith(("RES:RANG ", "RES ")) and c._flag(session, c.LED_QUERY) != "OFF":
                    raise LoadError("cr_led_enabled", "Disable CR-LED before Sequence setup.")
                c._mutation_off(session, stop, on_input_state=on_input_state)
                c._write(session, write)
    _sequence_fixed_readback(session, scope, settings, stop, on_input_state=on_input_state)


def _sequence_fixed_readback(session, scope, expected, stop, *, on_input_state):
    if scope == "cc":
        observed = c._settings(session)
        if isinstance(session, ControlSimulator):
            c._check_settings(session, observed)
        if (observed["function_mode"] not in {"FIX", "FIXED"}
                or observed["function"] not in {"CURR", "CURRENT"}
                or observed["range"] != expected["range"]
                or not c._current_within(observed["current_a"], expected["current"], expected["range"])):
            raise LoadError("readback_mismatch", "CC settings differ from the Sequence setup.", 3)
        if "rise_slew" in expected:
            slew = fixed_slew_status(session)
            if not slew["configured"] or any(
                Decimal(slew[f"{field}_a_per_us"]) != expected[field] for field in ("rise_slew", "fall_slew")
            ):
                raise LoadError("readback_mismatch", "CC slew differs from the Sequence setup.", 3)
    else:
        snapshot = _snapshot(session, scope)
        on_input_state(snapshot["input_state"])
        try:
            _match(snapshot, expected)
        except LoadError as exc:
            exc.details["input_state"] = snapshot["input_state"]
            raise
    c._mutation_off(session, stop, on_input_state=on_input_state)


def sequence_input_on(session, setup, stop, *, on_attempt, on_remote_attempt, on_input_state):
    """Recheck the exact last setup and interlocks before and after Remote."""
    action, settings = setup
    scope = action.removeprefix("set-")

    def check():
        _setup_guard(session, stop, on_input_state=on_input_state)
        _sequence_fixed_readback(session, scope, settings, stop, on_input_state=on_input_state)
        if c._flag(session, "INP:TIM?") != "OFF":
            raise LoadError("input_timer_enabled", "Disable Input Timer before Sequence Input ON.")
        if scope != "cc" and c._flag(session, c.SLOW_RISE_QUERY) != "OFF":
            raise LoadError("current_slow_rise_enabled", "Disable Current Slow Rise before Input ON.")
        c._mutation_off(session, stop, on_input_state=on_input_state)
        return {}

    c._turn_input_on(session, check, on_attempt=on_attempt, on_remote_attempt=on_remote_attempt)


def _guard_settings(session, *, modes=_FIXED, short_trial=False):
    try:
        c._input_off(session)
    except LoadError as exc:
        exc.details["manual_action_required"] = True
        raise
    mode, function = c._load_mode(session)
    if mode not in modes or function not in _CURRENT or c._flag(session, "TRAN?") != "OFF":
        raise LoadError("unsafe_mode", "The isolated settings trial requires CC and Transient OFF.")
    if c._flag(session, "INP:TIM?") != "OFF":
        raise LoadError("input_timer_enabled", "Disable Input Timer before the isolated settings trial.")
    if not short_trial and c._flag(session, readback.SHORT_QUERY) != "OFF":
        raise LoadError("unsafe_mode", "Short must be OFF for the isolated settings trial.")


def _von(session):
    values = readback.von_status(session)
    return c.validate_von(values["threshold_v"], values["latch"]), values["latch"]


def _von_writes(settings):
    voltage, latch = settings
    return (f"VOLT:ON {voltage:f}", f"VOLT:LATC {int(latch == 'on')}")


def _slew(session, range_name):
    if readback._range(session, "CC")[0] != range_name:
        raise LoadError("unsafe_mode", "The CC Range changed during the same-range Slew trial.", 3)
    values = readback.fixed_slew_status(session)
    rise, fall = (Decimal(values[field + "_a_per_us"]) for field in readback.SLEW_QUERIES)
    # Readback is validated against the instrument limits by fixed_slew_status.
    # The smaller user-programmable limits still apply to every trial write.
    return rise, fall


def _slew_writes(settings):
    return tuple(f"{stem} {value:f}" for stem, value in zip(readback.SLEW_QUERIES.values(), settings))


def _list_settings(session, *, expected_count=None):
    raw = readback._list_configuration(session, expected_count=expected_count)
    if raw["range"] is None:
        raise LoadError("list_baseline_unrestorable", "The original LIST current range cannot be restored.", 3,
                        query="LIST:RANG?", observed=str(raw["range_readback_a"]))
    return c.validate_list_cc({key: raw[key] for key in c.LIST_FIELDS})


def _require_restorable_list_fixed(fixed, baseline):
    if (Decimal(str(fixed["range_readback_a"])) < Decimal(str(fixed["current_a"]))
            or Decimal(str(fixed["current_a"])) > c.RANGE_LIMITS[baseline["range"]]):
        raise LoadError("list_baseline_unrestorable",
                        "Fixed CC settings cannot safely survive the LIST range selection.", 3,
                        query="CURR:RANG?")


def _restore_list_fixed(session, fixed):
    # Entering LIST selects its current range, which persists after FIX.
    # Restore the original numeric selector only with a confirmed Fixed CC
    # selection and unchanged setpoint; do not mask an unrelated mismatch.
    _guard_settings(session)
    actual = readback._fixed(session, "CC")
    if actual["current_a"] != fixed["current_a"]:
        raise _settings_mismatch("Original Fixed CC setpoint was not restored.")
    if actual["range_readback_a"] != fixed["range_readback_a"]:
        c._input_off(session)
        c._write(session, f"CURR:RANG {Decimal(str(fixed['range_readback_a'])):f}")
        actual = readback._fixed(session, "CC")
    if actual != fixed:
        raise _settings_mismatch("Original Fixed CC settings were not restored.")


def _selection_guard(session, *, allow_transient=False):
    """Only switch a known, unloaded mode with all relevant interlocks OFF."""
    c._input_off(session)
    original = readback._selection(session)
    modes = {"fixed", "list", "transient"} if allow_transient else {"fixed", "list"}
    if (original["active_mode"] not in modes or (original["transient_enabled"] and not allow_transient)
            or c._flag(session, readback.SHORT_QUERY) != "OFF"
            or c._flag(session, "INP:TIM?") != "OFF"
            or c._flag(session, c.SLOW_RISE_QUERY) != "OFF"
            or c._check_mode_change(session)):
        raise LoadError("unsafe_mode", "Settings mode changes require Input, Short, Timer, Transient and Slow Rise OFF.")
    if original["active_mode"] == "list" and (original["function"] != "CC" or original["transient_enabled"]):
        raise LoadError("unsafe_mode", "Only CC LIST with Transient OFF can be restored.")
    return original


def _select_fixed(session, function, write, *, allow_transient=False):
    state = _selection_guard(session, allow_transient=allow_transient)
    if function == "CR" and c._flag(session, c.LED_QUERY) != "OFF":
        raise LoadError("unsafe_mode", "Plain CR settings require LED OFF.")
    if state["transient_enabled"]:
        write("TRAN OFF")
        state = _selection_guard(session)
    if state["active_mode"] == "list":
        write("FUNC:MODE FIX")
        state = _selection_guard(session)
    if state["function"] != function:
        write(f"FUNC {c.TRANSIENT_FUNCTIONS[function]}")
    state = _selection_guard(session)
    if state["active_mode"] != "fixed" or state["function"] != function:
        raise _settings_mismatch("Fixed mode selection did not match the settings trial.")



def _settings_mismatch(message):
    return LoadError("readback_mismatch", message, 3)
