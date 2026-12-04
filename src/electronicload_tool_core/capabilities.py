"""Offline FG planning metadata from the registered Core policy."""

from . import control as c, protection, readback, readonly
from .errors import LoadError
from .identity import MANUFACTURER, MODEL_ID, MODEL_TOKEN
from .visa import PRODUCT_BACKEND, PRODUCT_TRANSPORTS


def _bounds(minimum, maximum, resolution=None):
    def numeric(value):
        return value if value is None or type(value) is int else float(value)

    return {"minimum": numeric(minimum), "maximum": numeric(maximum),
            "resolution": numeric(resolution)}


def capabilities(model_id=None):
    """Describe planning limits, not detected identity or runtime authorization."""
    if model_id is not None and model_id != MODEL_ID:
        raise LoadError("unsupported_model", "The requested model profile is not registered.")
    cc = {name: _bounds(0, maximum, c.RANGE_RESOLUTION[name])
          for name, maximum in c.RANGE_LIMITS.items()}
    cv = {name: _bounds(c.CV_MIN_VOLTAGE, maximum, c.CV_RESOLUTION[name])
          for name, maximum in c.CV_RANGE_LIMITS.items()}
    cr = {name: _bounds(*limits) for name, limits in c.CR_RANGE_LIMITS.items()}
    slew = {name: _bounds(*limits) for name, limits in c.SLEW_LIMITS.items()}
    slew_readback = {name: _bounds(*limits) for name, limits in c.SLEW_READBACK_LIMITS.items()}
    fixed = {
        "CC": {"command": "set-cc", "parameter": "current", "unit": "A", "ranges": cc,
               "slew": {"unit": "A/us", "paired": True, "parameters": ["rise_slew", "fall_slew"],
                        "ranges": slew, "readback_ranges": slew_readback}},
        "CV": {"command": "set-cv", "parameter": "voltage", "unit": "V", "ranges": cv},
        "CR": {"command": "set-cr", "parameter": "resistance", "unit": "ohm", "ranges": cr},
        "CW": {"command": "set-cw", "parameter": "power", "unit": "W",
               "range_options": [], "limits": _bounds(0, c.CW_MAX_POWER, c.CW_RESOLUTION)},
        "CR-LED": {"command": "set-cr-led", "parameter": "resistance", "unit": "ohm",
                   "ranges": cr, "vdrop": {"unit": "V", "minimum": 0, "maximum": None,
                                           "resolution": None, "maximum_source": "instrument"}},
    }
    for mode in ("CC", "CV", "CR", "CR-LED"):
        fixed[mode]["range_options"] = list(c.FIXED_RANGE_CHOICES)
    commands = {
        *(mode["command"] for mode in fixed.values()), "input-on", "input-off", "identify",
        "measure", "input-state", "readback", "set-von", "von-status",
        *c.AVERAGE_COMMANDS, *c.SLOW_RISE_COMMANDS, *c.INPUT_TIMER_COMMANDS,
        *protection.COMMANDS, readonly.ERROR_QUEUE_COMMAND,
    }
    # Protection and readback have their own exact registered-model dispatchers.
    live_commands = (c.PRODUCT_LIVE_COMMANDS | readonly.PRODUCT_LIVE_COMMANDS
                     | set(protection.COMMANDS) | set(readback.COMMANDS))
    return {
        "selection": {"requested_model": model_id,
                      "source": "requested_model" if model_id is not None else "default_policy"},
        "runtime_identity": {"detection_performed": False, "model_id": None},
        "model": {"manufacturer": MANUFACTURER, "canonical_model": MODEL_TOKEN, "model_id": MODEL_ID},
        "connection": {"transports": list(PRODUCT_TRANSPORTS), "backend": PRODUCT_BACKEND,
                       "visa_backend": "@ivi", "explicit_resource_required": True},
        "fixed_modes": fixed,
        "auto_range": "software_low_then_high",
        "protection": {
            "parameters": {name: {**_bounds(0, maximum), "unit": protection.UNITS[name]}
                           for name, maximum in protection.LIMITS.items()},
            "software_current_enabled": {"type": "boolean"},
            "hardware_power_readback_maximum": float(protection.HARDWARE_POWER_READBACK_MAX),
            "restore_defaults": list(protection.DEFAULTS),
            "explicit_confirmation_required": True,
        },
        "average": {"count": _bounds(*c.AVERAGE_LIMITS, 1), "integer": True},
        "von": {"voltage": _bounds(0, c.VON_MAX_VOLTAGE), "latch": ["on", "off"],
                "live_setup_modes": ["CC"]},
        "current_slow_rise": {"enable_modes": ["CC"], "input_off_required": True,
                              "blocks_non_cc_selection": True, "persistent": True},
        "input_timer": {"seconds": _bounds(*c.INPUT_TIMER_LIMITS, 1), "integer": True,
                        "live_setup_modes": ["CC"], "simulate_setup_modes": ["CC", "CV", "CR", "CW"],
                        "input_off_required": True, "persistent": True,
                        "live_auto_off": True, "simulate_auto_off": False},
        "error_queue": {"command": readonly.ERROR_QUEUE_COMMAND, "all_argument": True,
                        "max_reads": readonly.MAX_ERROR_READS, "destructive_read": True},
        "support": {command: {"simulate": True, "dry_run": True,
                              "product_live": command in live_commands}
                    for command in sorted(commands)},
        "preconditions": {
            "fixed_setup_live": ["input_off", "short_off", "transient_off", "not_list"],
            "non_cc_setup": ["slow_rise_off"],
            "ordinary_cr_to_cc": "blocked_live",
            "cr_led_exit": "confirm_led_off",
            "cr_led_input_on": "blocked_live",
            "non_cc_input_on": ["slow_rise_off", "timer_off"],
            "input_on": ["core_runtime_checks"],
            "worker_input_on_live": ["worker_allow_input_on", "confirm_input_on"],
            "cli_input_on_live": ["confirm"],
            "protection_mutation": ["input_off", "explicit_confirmation"],
            "average_set": ["input_off"],
            "von_set_live": ["fixed_cc", "input_off", "short_off", "transient_off", "timer_off"],
            "cc_slew_live": ["fixed_cc", "input_off", "short_off", "transient_off", "timer_off"],
            "timer_live_setup": ["fixed_cc", "input_off", "short_off", "transient_off"],
            "slow_rise_enable": ["fixed_cc", "input_off", "transient_off"],
        },
    }
