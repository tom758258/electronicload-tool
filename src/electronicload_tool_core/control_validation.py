"""Validate electronic load control parameters without instrument I/O."""

from decimal import Decimal, InvalidOperation, localcontext

from .errors import LoadError

TRANSIENT_SETUP_COMMANDS = {"set-transient-cc": "CC", "set-transient-cv": "CV",
                            "set-transient-cr": "CR", "set-transient-cw": "CW"}
LIST_FIELDS = frozenset({"range", "repeat_count", "steps"})
LIST_MIN_STEPS, LIST_MAX_STEPS = 2, 84
LIST_MIN_SLOT, LIST_MAX_SLOT = 1, 7
LIST_INFINITE_REPEAT = 65536
CR_COMMANDS = ("set-cr", "set-cr-led")
FIXED_RANGE_CHOICES = ("auto", "low", "high")
# IT8800 User Manual V2.7, IT8812C table (printed p.40): slew bounds,
# not a documented decimal step. Programming Guide V2.1 pp.48,50-51.
SLEW_LIMITS = {"low": (Decimal("0.0001"), Decimal("0.25")),
               "high": (Decimal("0.001"), Decimal("2.5"))}
# IT8811/12/12B/12C User Manual V2.7, section 3.18.
LIST_WIDTH_LIMITS = (Decimal("0.00002"), Decimal("3600"))
RANGE_LIMITS = {"low": 6.0, "high": 60.0}
RANGE_RESOLUTION = {"low": Decimal("0.0001"), "high": Decimal("0.001")}
CV_RANGE_LIMITS = {"low": Decimal("18"), "high": Decimal("120")}
CV_RESOLUTION = {"low": Decimal("0.001"), "high": Decimal("0.01")}
CV_MIN_VOLTAGE = Decimal("0.1")
# VON bound: IT8800 VOLT:ON 0..MAX and IT8812C rated input voltage.
VON_MAX_VOLTAGE = Decimal("120")
CR_RANGE_LIMITS = {
    "low": (Decimal("0.05"), Decimal("10")),
    "high": (Decimal("10"), Decimal("7500")),
}
# CW validation bounds; actual LIVE permission is determined by the exact support policy.
CW_MAX_POWER = Decimal("250")
CW_RESOLUTION = Decimal("0.01")
AVERAGE_LIMITS = (2, 16)
INPUT_TIMER_LIMITS = (1, 60000)


def _decimal(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise LoadError("invalid_current", "Current must be a finite numeric value.")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise LoadError("invalid_current", "Current must be a finite numeric value.") from exc
    if not result.is_finite():
        raise LoadError("invalid_current", "Current must be finite.")
    return result


def validate_current(value: object, range_name: str) -> Decimal:
    if range_name not in RANGE_LIMITS:
        raise LoadError("invalid_range", "Range must be low or high.")
    current = _decimal(value)
    if current < 0 or current > Decimal(str(RANGE_LIMITS[range_name])):
        raise LoadError("current_out_of_range", "Current is outside the selected range.")
    if current != current.quantize(RANGE_RESOLUTION[range_name]):
        raise LoadError("invalid_current_resolution", "Current exceeds the range's programming resolution.")
    return current


def validate_fixed_cc_slew(range_name: str, rise_slew: object, fall_slew: object) -> dict:
    if rise_slew is None and fall_slew is None:
        return {}
    if rise_slew is None or fall_slew is None:
        raise LoadError("argument_error", "Supply both rising and falling slew rates.")
    low, high = SLEW_LIMITS[range_name]
    settings = {}
    for field, value in (("rise_slew", rise_slew), ("fall_slew", fall_slew)):
        try:
            slew = _decimal(value)
        except LoadError as exc:
            raise LoadError("invalid_slew", "Slew must be a finite number.", field=field) from exc
        if not low <= slew <= high:
            raise LoadError("slew_out_of_range", "Slew is outside the selected range.", field=field)
        settings[f"{field}_a_per_us"] = str(slew)
    return settings


def validate_input_timer(seconds: object) -> int:
    if type(seconds) is not int or not INPUT_TIMER_LIMITS[0] <= seconds <= INPUT_TIMER_LIMITS[1]:
        raise LoadError("invalid_input_timer", "Timer seconds must be an integer from 1 through 60000.")
    return seconds


def validate_average(count: object) -> int:
    if type(count) is not int or not AVERAGE_LIMITS[0] <= count <= AVERAGE_LIMITS[1]:
        raise LoadError("invalid_average_count", "Average count must be an integer from 2 through 16.")
    return count


def validate_von(voltage: object, latch: object) -> Decimal:
    if voltage is None or latch not in ("on", "off"):
        raise LoadError("argument_error", "VON requires voltage and latch (on or off).")
    try:
        threshold = _decimal(voltage)
    except LoadError as exc:
        raise LoadError("invalid_voltage", "VON threshold must be a finite number.") from exc
    if not 0 <= threshold <= VON_MAX_VOLTAGE:
        raise LoadError("voltage_out_of_range", "VON threshold must be 0 through 120 V.")
    return threshold


def validate_transient_cc(arguments: dict) -> dict:
    """Validate a complete offline request before selecting range or changing state."""
    if not isinstance(arguments, dict):
        raise LoadError("argument_error", "Transient setup requires an object.")
    mode = arguments.get("transient_mode")
    widths = {"continuous": {"width_a", "width_b"}, "pulse": {"pulse_width"}, "toggle": set()}
    if not isinstance(mode, str) or mode not in widths:
        raise LoadError("argument_error", "Transient mode must be continuous, pulse or toggle.")
    required = {"transient_mode", "range", "level_a", "level_b", "rise_slew", "fall_slew"}
    if set(arguments) != required | widths[mode]:
        raise LoadError("argument_error", "Supply exactly the fields required by the transient mode.")
    selected = arguments["range"]
    if not isinstance(selected, str) or selected not in {"auto", "low", "high"}:
        raise LoadError("invalid_range", "Transient range must be auto, low or high.")
    values = {}
    for field in required - {"transient_mode", "range"} | widths[mode]:
        try:
            values[field] = _decimal(arguments[field])
        except LoadError as exc:
            raise LoadError("invalid_transient_value", "Transient values must be finite numbers.",
                            field=field) from exc
    for field in widths[mode]:
        value = values[field]
        if not Decimal("0.00002") <= value <= Decimal("3600"):
            raise LoadError("width_out_of_range", "Width must be 0.00002 through 3600 seconds.",
                            field=field)
        if value != value.quantize(Decimal("0.000001")):
            raise LoadError("invalid_width_resolution", "Width must be a multiple of 0.000001 s.",
                            field=field)
    errors = {}
    for candidate in ("low", "high") if selected == "auto" else (selected,):
        try:
            for field in ("level_a", "level_b"):
                # Avoid Decimal context rounding even for long numeric tokens.
                with localcontext() as context:
                    context.prec = max(28, len(values[field].as_tuple().digits) + 8)
                    validate_current(values[field], candidate)
                # A tiny remainder can underflow; equality still rejects off-step input.
                if values[field] != values[field].quantize(RANGE_RESOLUTION[candidate]):
                    raise LoadError("invalid_current_resolution",
                                    "Current exceeds the range's programming resolution.")
            for field in ("rise_slew", "fall_slew"):
                low, high = SLEW_LIMITS[candidate]
                if not low <= values[field] <= high:
                    raise LoadError("slew_out_of_range", "Slew is outside the selected range.",
                                    field=field)
        except LoadError as exc:
            if selected != "auto":
                raise
            errors[candidate] = exc.code
        else:
            return {"transient_mode": mode, "range": candidate, **values}
    raise LoadError("no_matching_range", "Neither range accepts the complete transient setup.",
                    ranges=errors)


def list_repeat_is_infinite(repeat_count):
    return repeat_count == LIST_INFINITE_REPEAT


def validate_list_slot(slot: object) -> int:
    if type(slot) is not int or not LIST_MIN_SLOT <= slot <= LIST_MAX_SLOT:
        raise LoadError("invalid_list_slot", f"LIST slot must be an integer from {LIST_MIN_SLOT} through {LIST_MAX_SLOT}.")
    return slot


def validate_list_cc(arguments: dict) -> dict:
    """Complete offline LIST validation; never infer a LIST width decimal step.

    IT8800 Programming Guide V2.1 pp.60–61: LIST current range, steps,
    count and per-step level/slew/seconds. User Manual V2.7 pp.31–32:
    LIST width bounds; pp.40–41: IT8812C current resolution and slew bounds.
    The T1/T2 1-us resolution is not documented as a LIST width step.
    """
    if not isinstance(arguments, dict) or set(arguments) != LIST_FIELDS:
        raise LoadError("argument_error", "LIST requires exactly range, repeat_count and steps.")
    selected = arguments["range"]
    if not isinstance(selected, str) or selected not in {"auto", "low", "high"}:
        raise LoadError("invalid_range", "LIST range must be auto, low or high.")
    repeat = arguments["repeat_count"]
    if type(repeat) is not int or not 1 <= repeat <= LIST_INFINITE_REPEAT:
        raise LoadError("invalid_repeat_count", f"Repeat count must be an integer from 1 to {LIST_INFINITE_REPEAT}.")
    raw_steps = arguments["steps"]
    if not isinstance(raw_steps, list) or not LIST_MIN_STEPS <= len(raw_steps) <= LIST_MAX_STEPS:
        raise LoadError("invalid_list_steps", f"LIST requires {LIST_MIN_STEPS} through {LIST_MAX_STEPS} steps.")
    fields = {"current_a", "slew_a_per_us", "width_s"}
    steps = []
    minimum_width, maximum_width = LIST_WIDTH_LIMITS
    for index, raw in enumerate(raw_steps, 1):
        if not isinstance(raw, dict) or set(raw) != fields:
            raise LoadError("argument_error", "Each LIST step requires current_a, slew_a_per_us, width_s.",
                            step=index)
        step = {}
        for field in fields:
            value = raw[field]
            if type(value) not in (int, float, Decimal):
                raise LoadError("invalid_list_value", "LIST step values must be finite JSON numbers.",
                                step=index, field=field)
            try:
                step[field] = _decimal(value)
            except LoadError as exc:
                raise LoadError("invalid_list_value", "LIST step values must be finite JSON numbers.",
                                step=index, field=field) from exc
        if not minimum_width <= step["width_s"] <= maximum_width:
            raise LoadError("width_out_of_range", "LIST width must be 0.00002 through 3600 seconds.",
                            step=index)
        steps.append(step)
    errors = {}
    for candidate in ("low", "high") if selected == "auto" else (selected,):
        try:
            for index, step in enumerate(steps, 1):
                current = step["current_a"]
                if not 0 <= current <= Decimal(str(RANGE_LIMITS[candidate])):
                    raise LoadError("current_out_of_range", "LIST current is outside the range.",
                                    step=index)
                # Equality prevents silent rounding, including long/tiny JSON tokens.
                if current != current.quantize(RANGE_RESOLUTION[candidate]):
                    raise LoadError("invalid_current_resolution", "LIST current exceeds range resolution.",
                                    step=index)
                minimum, maximum = SLEW_LIMITS[candidate]
                if not minimum <= step["slew_a_per_us"] <= maximum:
                    raise LoadError("slew_out_of_range", "LIST slew is outside the range.", step=index)
        except LoadError as exc:
            if selected != "auto":
                raise
            errors[candidate] = exc.code
        else:
            return {"range": candidate, "repeat_count": repeat, "steps": steps}
    raise LoadError("no_matching_range", "Neither range accepts the complete LIST.", ranges=errors)


def validate_voltage(value: object, range_name: str) -> Decimal:
    if range_name not in CV_RANGE_LIMITS:
        raise LoadError("invalid_range", "Range must be low or high.")
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise LoadError("invalid_voltage", "Voltage must be a finite numeric value.")
    try:
        voltage = Decimal(str(value))
    except InvalidOperation as exc:
        raise LoadError("invalid_voltage", "Voltage must be finite.") from exc
    if not voltage.is_finite():
        raise LoadError("invalid_voltage", "Voltage must be finite.")
    if not CV_MIN_VOLTAGE <= voltage <= CV_RANGE_LIMITS[range_name]:
        raise LoadError("voltage_out_of_range", "Voltage is outside the selected range.")
    if voltage != voltage.quantize(CV_RESOLUTION[range_name]):
        raise LoadError("invalid_voltage_resolution", "Voltage exceeds range resolution.")
    return voltage


def validate_resistance(value: object, range_name: str) -> Decimal:
    if not isinstance(range_name, str) or range_name not in CR_RANGE_LIMITS:
        raise LoadError("invalid_range", "Range must be low or high.")
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise LoadError("invalid_resistance", "Resistance must be a finite numeric value.")
    try:
        resistance = Decimal(str(value))
    except InvalidOperation as exc:
        raise LoadError("invalid_resistance", "Resistance must be finite.") from exc
    if not resistance.is_finite():
        raise LoadError("invalid_resistance", "Resistance must be finite.")
    minimum, maximum = CR_RANGE_LIMITS[range_name]
    if not minimum <= resistance <= maximum:
        raise LoadError("resistance_out_of_range", "Resistance is outside the selected range.")
    # The published 16-bit resolution does not establish a fixed decimal step.
    return resistance


def validate_vdrop(value: object) -> Decimal:
    try:
        voltage = _decimal(value)
    except LoadError as exc:
        raise LoadError("invalid_vdrop", "Vdrop must be a finite nonnegative number.") from exc
    if voltage < 0:
        raise LoadError("invalid_vdrop", "Vdrop must be a finite nonnegative number.")
    return voltage


def resolve_fixed_range(command: str, value: object, selection: str) -> str:
    """Validate the original setpoint and resolve software Auto before any I/O."""
    validators = {"set-cc": validate_current, "set-cv": validate_voltage,
                  **dict.fromkeys(CR_COMMANDS, validate_resistance)}
    if command not in validators:
        raise LoadError("argument_error", "Fixed range requires CC, CV or CR.")
    if not isinstance(selection, str) or selection not in FIXED_RANGE_CHOICES:
        raise LoadError("invalid_range", "Range must be auto, low or high.")
    errors = {}
    for candidate in ("low", "high") if selection == "auto" else (selection,):
        try:
            validators[command](value, candidate)
        except LoadError as exc:
            # Invalid types/nonfinite values retain their established error codes.
            if selection != "auto" or exc.code in {
                    "invalid_current", "invalid_voltage", "invalid_resistance"}:
                raise
            errors[candidate] = exc.code
        else:
            return candidate
    raise LoadError("no_matching_range", "Neither range accepts the Fixed setpoint.", ranges=errors)


def validate_power(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise LoadError("invalid_power", "Power must be a finite numeric value.")
    try:
        power = Decimal(str(value))
    except InvalidOperation as exc:
        raise LoadError("invalid_power", "Power must be finite.") from exc
    if not power.is_finite():
        raise LoadError("invalid_power", "Power must be finite.")
    if not 0 <= power <= CW_MAX_POWER:
        raise LoadError("power_out_of_range", "Power must be between 0 and 250 W.")
    # Compare without replacing the original value: never round a requested setpoint.
    if power != power.quantize(CW_RESOLUTION):
        raise LoadError("invalid_power_resolution", "Power must be a multiple of 0.01 W.")
    return power


def validate_transient(command: str, arguments: dict) -> dict:
    """Validate one complete setup; CV/CR/CW have no slew or documented width step."""
    if command == "set-transient-cc":
        return validate_transient_cc(arguments)
    if command not in TRANSIENT_SETUP_COMMANDS or not isinstance(arguments, dict):
        raise LoadError("argument_error", "Transient setup requires a command and object.")
    mode = arguments.get("transient_mode")
    widths = {"continuous": {"width_a", "width_b"}, "pulse": {"pulse_width"}, "toggle": set()}
    if not isinstance(mode, str) or mode not in widths:
        raise LoadError("argument_error", "Transient mode must be continuous, pulse or toggle.")
    required = {"transient_mode", "level_a", "level_b"}
    if command != "set-transient-cw":
        required.add("range")
    if set(arguments) != required | widths[mode]:
        raise LoadError("argument_error", "Supply exactly the fields required by the transient mode.")
    selected = arguments.get("range")
    if command != "set-transient-cw" and (
            not isinstance(selected, str) or selected not in FIXED_RANGE_CHOICES):
        raise LoadError("invalid_range", "Transient range must be auto, low or high.")
    values = {}
    for field in {"level_a", "level_b"} | widths[mode]:
        try:
            values[field] = _decimal(arguments[field])
        except LoadError as exc:
            raise LoadError("invalid_transient_value", "Transient values must be finite numbers.",
                            field=field) from exc
    for field in widths[mode]:
        if not Decimal("0.00002") <= values[field] <= Decimal("3600"):
            raise LoadError("width_out_of_range", "Width must be 0.00002 through 3600 seconds.",
                            field=field)
    validator = {"set-transient-cv": validate_voltage, "set-transient-cr": validate_resistance,
                 "set-transient-cw": validate_power}[command]
    errors = {}
    for candidate in ("low", "high") if selected == "auto" else (selected,):
        try:
            for field in ("level_a", "level_b"):
                with localcontext() as context:
                    context.prec = max(28, len(values[field].as_tuple().digits) + 8)
                    if command == "set-transient-cw":
                        validator(values[field])
                    else:
                        validator(values[field], candidate)
        except LoadError as exc:
            if selected != "auto":
                raise
            errors[candidate] = exc.code
        else:
            return {"transient_mode": mode, **({"range": candidate} if selected else {}), **values}
    raise LoadError("no_matching_range", "Neither range accepts the complete transient setup.",
                    ranges=errors)
