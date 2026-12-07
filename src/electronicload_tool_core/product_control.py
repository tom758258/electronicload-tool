"""IT8812C Product control: native operations, not Contributor trials."""

from decimal import Decimal

from . import control as c, native_control as native, readback
from .native_control import _guard_settings, _list_settings, _slew, _slew_writes, _von, _von_writes
from .errors import LoadError
from .identity import parse_identity
from .simulator import transient_settings
from .trigger import (PRODUCT_LIST_SOURCES, PRODUCT_TRANSIENT_SOURCES, SOURCE_TOKENS,
                      software_trigger, validate_setup)
from .visa import open_request_session, require_trusted_session


def _fixed_setup(session, command, settings, stop):
    c._fixed_setup_guard(session, stop)
    scope = command.removeprefix("set-")
    completed_steps = []
    snapshot = native._perform(session, command, scope, settings,
                               native._sequence(scope, settings), stop, identified=True,
                               preserve_setup_evidence=True, setup_completed_steps=completed_steps)
    try:
        final = readback._fixed(session, scope.upper(), expected=settings)
        # Native setup already confirmed OFF after its snapshot. Do not hide
        # an inconsistent earlier ON behind the final setpoint readback.
        if snapshot["input_state"] != "OFF":
            raise LoadError("unsafe_input_state", "Fixed setup readback observed unexpected Input ON.", 3)
    except LoadError as exc:
        exc.details.setdefault("phase", "readback")
        exc.details["completed_steps"] = completed_steps
        exc.details["previous_readback"] = snapshot
        exc.details.setdefault("input_state", "OFF")
        if snapshot["input_state"] != "OFF":
            exc.details["observed_input_state"] = snapshot["input_state"]
        raise
    return {**snapshot, **final}


def _timer_off(session):
    if c._flag(session, "INP:TIM?") != "OFF":
        raise LoadError("input_timer_enabled", "Disable Input Timer before this operation.")


def _transient_setup_guard(session, stop):
    _timer_off(session)
    c._fixed_setup_guard(session, stop)


def _dynamic(session, selection):
    function = selection["function"]
    trigger = native._trigger_snapshot(session)
    source = trigger["source"]
    # Contributor evidence: HOLD across all four Transient functions; TIMER
    # for CC; BUS/EXTERNAL with finite CC LIST. Do not infer other combinations.
    if selection["active_mode"] == "list":
        if function != "CC" or source not in PRODUCT_LIST_SOURCES:
            raise LoadError("unsupported_live_scope", "Selected LIST Trigger combination is not supported.")
        configuration = native._finite_list(_list_settings(session))
        native._list_snapshot(session, configuration)
        return configuration, trigger
    if source not in PRODUCT_TRANSIENT_SOURCES and not (function == "CC" and source == "TIMER"):
        raise LoadError("unsupported_live_scope", "Selected powered Transient Trigger combination is not supported.")
    scope = "transient-" + function.lower()
    snapshot = native._snapshot(session, scope, require_hold=False)
    return native._configuration(scope, snapshot["configuration"]), trigger


def _transient_result(function, result):
    """Serialize only the configuration and state actually verified by native control."""
    raw = result.get("configuration")
    configuration = None
    if raw is not None:
        values = {key: value if key in {"transient_mode", "range"} else Decimal(value)
                  for key, value in raw.items()}
        configuration = transient_settings(function, values)
    return {**result, "configured": True if configuration is not None else None,
            "function": function if configuration is not None else None,
            "mode": configuration["transient_mode"] if configuration is not None else None,
            "range": configuration.get("range") if configuration is not None else None,
            "last_trigger": None, "configuration": configuration,
            "state_source": "instrument_readback"}


def _fixed_cc_input_on(session, stop):
    # Keep the original Fixed CC checks and ON/OFF confirmation.
    def check_cc():
        settings = c._check_input_on_conditions(session, stop, allow_cv=False,
                                                allow_cr=False, allow_cw=False)
        if c._flag(session, "INP:TIM?") == "ON":
            timer = native._input_timer_snapshot(session)
            if not timer["enabled"] or timer["input_state"] != "OFF":
                raise LoadError("unsafe_input_state", "Timer Input OFF is not confirmed.",
                                observed_input_state=timer["input_state"], input_state=timer["input_state"])
        if stop is not None and stop.is_set():
            raise LoadError("stopping", "Input ON was blocked because Worker is stopping.")
        return settings
    return c._turn_input_on(session, check_cc)


def _input_on(session, confirmed, stop, *, expected_scope=None, expected=None):
    if confirmed is not True:
        raise LoadError("confirmation_required", "Input ON needs explicit confirmation.")
    if stop is not None and stop.is_set():
        raise LoadError("stopping", "Input ON was blocked because Worker is stopping.")
    if c._flag(session, "INP:STAT?") != "OFF":
        raise LoadError("already_on", "Input is already ON.")
    selection = readback._selection(session)
    if expected_scope is not None and (selection["active_mode"] != "fixed"
                                       or selection["function"].lower() != expected_scope):
        raise LoadError("unsafe_mode", "Physical mode does not match validation scope.")
    if selection["active_mode"] != "fixed":
        _timer_off(session)
        settings, trigger = _dynamic(session, selection)
        if selection["active_mode"] == "list":
            return native._execute_list(session, "input-on", settings, trigger, [], stop)
        scope = "transient-" + selection["function"].lower()
        result = native._perform(session, "input-on", scope, settings, [], stop, trigger=trigger,
                                 trigger_scope=True, identified=True)
        return _transient_result(selection["function"], result)
    function = selection["function"]
    if function == "CC":
        return _fixed_cc_input_on(session, stop)
    scope = function.lower()
    snapshot = native._snapshot(session, scope)
    if snapshot["input_state"] != "OFF":
        raise LoadError("unsafe_input_state", "Input ON preflight observed unexpected Input ON.", 3,
                        previous_readback=snapshot, observed_input_state=snapshot["input_state"],
                        input_state=snapshot["input_state"])
    settings = expected if expected is not None else native._configuration(scope, snapshot["configuration"])
    if expected is not None:
        native._match(snapshot, settings)

    def check():
        _timer_off(session)
        if c._flag(session, c.SLOW_RISE_QUERY) != "OFF":
            raise LoadError("current_slow_rise_enabled", "Disable Current Slow Rise first.")
        observed = native._snapshot(session, scope)
        guard_states = []
        try:
            native._match(observed, settings)
            c._mutation_off(session, stop, on_input_state=guard_states.append)
            if observed["input_state"] != "OFF":
                raise LoadError("unsafe_input_state", "Input ON preflight observed unexpected Input ON.", 3)
        except LoadError as exc:
            exc.details["previous_readback"] = observed
            exc.details["observed_input_state"] = observed["input_state"]
            if guard_states:
                exc.details.setdefault("input_state", guard_states[-1])
            elif exc.code == "readback_mismatch":
                # The final guard was not reached; retain the snapshot observation.
                exc.details.setdefault("input_state", observed["input_state"])
            raise
        return observed

    return c._turn_input_on(session, check)


def _auxiliary(session, command, voltage, latch, stop):
    # The physical Short evidence is isolated with Input OFF only. Never
    # promote the simulator's powered Short behavior into LIVE permission.
    if command in {"short-on", "short-off"}:
        enable = command == "short-on"
        def guard():
            _guard_settings(session, short_trial=True)
            c._mutation_off(session, stop)
        guard()
        c._write(session, "SYST:REM")
        guard()
        c._write(session, native.short_write(enable))
        c._input_off(session)
        observed = c._flag(session, readback.SHORT_QUERY)
        if observed != ("ON" if enable else "OFF"):
            raise LoadError("short_state_not_confirmed", "Short state was not confirmed.", 3,
                            short_state="UNKNOWN")
        return {"short_state": observed, "input_state": "OFF"}
    expected = (c.validate_von(voltage, latch), latch)
    def guard():
        _guard_settings(session)
        c._mutation_off(session, stop)
    completed = []
    pending = None
    phase = "execution"
    verified = None
    try:
        guard()
        pending = "SYST:REM"
        c._write(session, pending)
        completed.append(pending)
        pending = None
        for write in _von_writes(expected):
            guard()
            pending = write
            c._write(session, write)
            completed.append(write)
            pending = None
        phase = "readback"
        observed = _von(session)
        if observed != expected:
            raise LoadError("readback_mismatch", "VON did not match the requested settings.", 3,
                            expected={"threshold_v": str(expected[0]), "latch": latch},
                            observed={"threshold_v": str(observed[0]), "latch": observed[1]})
        verified = {"threshold_v": str(observed[0]), "latch": observed[1]}
        c._input_off(session)
    except LoadError as exc:
        exc.details.update(phase=phase, completed_steps=completed)
        if pending is not None:
            exc.details["attempted_write"] = pending
        if verified is not None:
            exc.details["previous_readback"] = verified
        raise
    return {"threshold_v": str(expected[0]), "latch": latch, "input_state": "OFF"}


def _set_slew(session, range_name, rise_slew, fall_slew, stop):
    slew = c.validate_fixed_cc_slew(range_name, rise_slew, fall_slew)
    expected = tuple(Decimal(slew[key]) for key in ("rise_slew_a_per_us", "fall_slew_a_per_us"))
    completed = []
    pending = None
    phase = "execution"
    verified = None
    try:
        _guard_settings(session)
        c._mutation_off(session, stop)
        pending = "SYST:REM"
        c._write(session, pending)
        completed.append(pending)
        pending = None
        for write in _slew_writes(expected):
            _guard_settings(session)
            if readback._range(session, "CC")[0] != range_name:
                raise LoadError("unsafe_mode", "CC range changed before Slew write.")
            c._mutation_off(session, stop)
            pending = write
            c._write(session, write)
            completed.append(write)
            pending = None
        phase = "readback"
        observed = _slew(session, range_name)
        if observed != expected:
            raise LoadError("readback_mismatch", "Fixed CC Slew did not match readback.", 3,
                            expected=slew, observed=dict(zip(slew, map(str, observed))))
        verified = dict(zip(slew, map(str, observed)))
        c._input_off(session)
    except LoadError as exc:
        exc.details.update(phase=phase, completed_steps=completed)
        if pending is not None:
            exc.details["attempted_write"] = pending
        if verified is not None:
            exc.details["previous_readback"] = verified
        raise
    return slew


def _list_slot(session, command, slot, stop):
    write = native.list_slot_write(command, slot)

    def guard(modes):
        _guard_settings(session, modes=modes)
        if c._check_mode_change(session):
            raise LoadError("unsafe_mode", "Disable CR-LED before LIST operations.")
        c._mutation_off(session, stop)

    mode, _ = c._load_mode(session)
    if command == "list-save":
        guard({"LIST"})
        expected = _list_settings(session)
        c._write(session, "SYST:REM")
        guard({"LIST"})
        if _list_settings(session) != expected:
            raise LoadError("readback_mismatch", "LIST buffer changed before Save.", 3)
        c._mutation_off(session, stop)
        c._write(session, write)
        guard({"LIST"})
        if _list_settings(session) != expected:
            raise LoadError("readback_mismatch", "LIST buffer changed during Save.", 3)
        return {**readback.snapshot(session, "list-status"), "slot": slot,
                "input_state": "OFF", "save_dispatched": True}

    guard({"FIX", "FIXED", "LIST"})
    c._write(session, "SYST:REM")
    guard({"FIX", "FIXED", "LIST"})
    if mode == "LIST":
        c._write(session, "FUNC:MODE FIX")
    guard({"FIX", "FIXED"})
    c._write(session, write)
    guard({"FIX", "FIXED"})
    observed = native._finite_list(_list_settings(session))
    c._write(session, "CURR 0")
    guard({"FIX", "FIXED"})
    c._write(session, "FUNC:MODE LIST")
    guard({"LIST"})
    native._list_snapshot(session, observed)
    c._input_off(session)
    return {**readback.snapshot(session, "list-status"), "slot": slot,
            "input_state": "OFF", "recall_dispatched": True, "configuration_readback": True}


def execute(command, *, resource, model_id, asrl, stop, current, voltage, resistance, power,
            range_name, confirmed, transient, validation_settings, list_configuration, slot,
            rise_slew, fall_slew, latch, seconds, count, vdrop, trigger_source, trigger_interval):
    if validation_settings is not None:
        raise LoadError("argument_error", "Product LIVE does not accept Contributor expected settings.")
    if command != "input-on" and confirmed:
        raise LoadError("argument_error", "Unexpected Input ON confirmation.")
    if command == "input-on" and confirmed is not True:
        raise LoadError("confirmation_required", "Input ON needs explicit confirmation.")
    if command in c.INPUT_TIMER_COMMANDS:
        return native.execute_input_timer(command, mode="live", resource=resource, seconds=seconds,
                                          current=None, range_name=None, expected=None, confirmed=False,
                                          stop=stop, model_id=model_id, asrl=asrl, product=True)
    if command in c.FIXED_RANGE_COMMANDS:
        value = {"set-cc": current, "set-cv": voltage, "set-cr": resistance,
                 "set-cr-led": resistance}[command]
        range_name = c.resolve_fixed_range(command, value, range_name)
    def operation(session):
        if command in c.AVERAGE_COMMANDS:
            return c._average(session, command, count, stop, preserve_setup_evidence=True)
        return _dispatch(session, command, stop=stop, current=current, voltage=voltage,
                         resistance=resistance, power=power, range_name=range_name,
                         confirmed=confirmed, transient=transient, list_configuration=list_configuration,
                         slot=slot, rise_slew=rise_slew, fall_slew=fall_slew, latch=latch,
                         vdrop=vdrop, trigger_source=trigger_source, trigger_interval=trigger_interval)

    return _execute_native(command, resource=resource, model_id=model_id, asrl=asrl, operation=operation)


def _execute_native(command, *, resource, model_id, asrl, operation, marker=None):
    """Shared physical session, identity, operation and foreground failure evidence."""
    result = None
    phase = "open"
    try:
        with open_request_session(resource, asrl, c.open_session, model_id=model_id) as (session, runtime):
            require_trusted_session(session)
            if command not in c.AVERAGE_COMMANDS:
                phase = "identity"
                parse_identity(c._query(session, "*IDN?"))
            phase = "execution"
            result = operation(session)
            phase = "cleanup"
        metadata = marker if marker is not None else ({"transport": "asrl"} if asrl is not None else {})
        return {**result, "visa": runtime, **metadata}
    except LoadError as exc:
        if command in {*c.FIXED_RANGE_COMMANDS, "set-cw", "input-on", "input-off",
                       "set-von", "von-status", *c.AVERAGE_COMMANDS, *c.SLOW_RISE_COMMANDS}:
            if command in c.AVERAGE_COMMANDS and (
                    exc.code in {"invalid_identity", "identity_mismatch"} or exc.details.get("query") == "*IDN?"):
                phase = "identity"
            exc.details.setdefault("phase", phase)
            # input_not_off is raised only after the guard observes a valid ON reply.
            if exc.code == "input_not_off":
                exc.details.setdefault("input_state", "ON")
            if result is not None and "input_state" in result:
                # Preserve the last confirmed state, not a claim that cleanup succeeded.
                exc.details.setdefault("input_state", result["input_state"])
            if result is not None and command not in {"input-on", "input-off"}:
                exc.details.setdefault("previous_readback", result)
            if command == "input-on":
                exc.details.setdefault("input_on_attempted", result is not None)
                if exc.code == "already_on":
                    exc.details.setdefault("input_state", "ON")
            elif command == "input-off":
                exc.details.setdefault("input_off_attempted", result is not None)
            if command in {"input-on", "input-off"}:
                exc.details.setdefault("input_state", "UNKNOWN")
        raise


def _dispatch(session, command, *, stop, current, voltage, resistance, power, range_name,
              confirmed, transient, list_configuration, slot, rise_slew, fall_slew, latch,
              vdrop, trigger_source, trigger_interval):
    if command in readback.CONTROL_STATUS_COMMANDS:
        return {**readback.snapshot(session, command), "state_source": "instrument_readback"}
    if command == "input-off":
        return c._turn_input_off(session)
    if command == "input-on":
        return _input_on(session, confirmed, stop)
    if command in c.SLOW_RISE_COMMANDS:
        return c._slow_rise(session, command, stop, preserve_setup_evidence=True)
    if command == "cr-led-status":
        return c._cr_status(session)
    if command in c.CR_COMMANDS:
        return c._cr_setup(session, c.validate_resistance(resistance, range_name), range_name,
                           c.validate_vdrop(vdrop) if command == "set-cr-led" else None, stop,
                           preserve_setup_evidence=True)
    if command == "set-cc":
        scope = "product"
        c._fixed_setup_guard(session, stop)
        origin = c._query(session, "FUNC?").upper()
        if origin in c.RESISTANCE_FUNCTIONS:
            # The Full reports skipped direct CR-to-CC handoff. The separately
            # verified CR-LED exit may clear an explicitly active LED.
            if c._flag(session, c.LED_QUERY) != "ON":
                raise LoadError("unsupported_live_scope", "CR-to-CC handoff is not physically validated.")
            scope = "cr-led"
        if stop is not None and stop.is_set():
            raise LoadError("stopping", "Configuration was blocked because Worker is stopping.")
        result = c._set_fixed_cc(session, current, range_name, stop, scope,
                                 preserve_setup_evidence=True)
        if rise_slew is not None:
            try:
                result.update(_set_slew(session, range_name, rise_slew, fall_slew, stop))
            except LoadError as exc:
                exc.details["previous_readback"] = {**result, **exc.details.get("previous_readback", {})}
                raise
        return result
    if command in {"set-cv", "set-cw"}:
        settings = ({"voltage": c.validate_voltage(voltage, range_name), "range": range_name}
                    if command == "set-cv" else {"power": c.validate_power(power)})
        return _fixed_setup(session, command, settings, stop)
    if command in c.AUXILIARY_COMMANDS:
        return _auxiliary(session, command, voltage, latch, stop)
    if command == "trigger-status":
        return {**native._serial(native._trigger_snapshot(session)),
                "input_state": c._flag(session, "INP:STAT?"), "state_source": "instrument_readback"}
    if command == "trigger-configure":
        settings = validate_setup(trigger_source, trigger_interval)
        writes = ([f"TRIG:TIM {settings['interval_s']:f}"] if "interval_s" in settings else [])
        writes.append(f"TRIG:SOUR {SOURCE_TOKENS[trigger_source]}")
        return native._configure_trigger(session, settings, writes, stop)
    if command in c.TRANSIENT_SETUP_COMMANDS:
        _transient_setup_guard(session, stop)
        scope = command.removeprefix("set-")
        settings = c.validate_transient(command, transient)
        trigger = native._trigger_snapshot(session)
        # Preserve explicit TIMER selection for the validated CC combination;
        # the original native Transient setup establishes HOLD otherwise.
        use_timer = scope == "transient-cc" and trigger["source"] == "TIMER"
        result = native._perform(session, command, scope, settings,
                                 native._sequence(scope, settings, set_hold=not use_timer), stop,
                                 trigger_scope=use_timer, identified=True)
        return _transient_result(scope.removeprefix("transient-").upper(), result)
    if command == "transient-disable":
        result = native._perform(session, command, "transient-cc", None, [], stop, identified=True)
        return _transient_result(None, result)
    if command in {"transient-enable", "transient-trigger"}:
        _timer_off(session)
        selection = readback._selection(session)
        if selection["active_mode"] == "list":
            raise LoadError("list_selected", "Exit LIST explicitly before Transient control.")
        settings, trigger = _dynamic(session, selection)
        if command == "transient-trigger":
            software_trigger(trigger["source"])
        result = native._perform(session, command, "transient-" + selection["function"].lower(),
                                 settings, [], stop, trigger=trigger, trigger_scope=True, identified=True)
        return _transient_result(selection["function"], result)
    if command == "set-list-cc":
        settings = native._finite_list(list_configuration)
        return native._execute_list(session, command, settings, None, native._list_writes(settings), stop)
    if command == "list-exit":
        return native._execute_list(session, command, None, None, [], stop)
    if command in {"list-save", "list-recall"}:
        return _list_slot(session, command, slot, stop)
    if command == "list-trigger":
        selection = readback._selection(session)
        if selection["active_mode"] != "list":
            raise LoadError("list_not_selected", "Select CC LIST first.")
        settings, trigger = _dynamic(session, selection)
        software_trigger(trigger["source"])
        return native._execute_list(session, command, settings, trigger, [], stop)
    raise LoadError("unsupported_live_scope", "Product LIVE command is not implemented.")
