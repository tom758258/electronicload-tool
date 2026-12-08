"""Exact Product control and bounded Contributor admission."""

from decimal import Decimal

from .errors import LoadError

# Exact IT8812C Product LIVE commands on USB and ASRL System VISA.
PRODUCT_LIVE_COMMANDS = frozenset({
    "set-cc", "set-cv", "set-cr", "set-cw", "input-on", "input-off",
    "set-transient-cc", "set-transient-cv", "set-transient-cr", "set-transient-cw",
    "transient-enable", "transient-disable", "transient-trigger", "transient-status",
    "set-list-cc", "list-save", "list-recall", "list-trigger", "list-status", "list-exit",
    "set-von", "von-status", "short-on", "short-off", "short-status",
    "set-input-timer", "input-timer-enable", "input-timer-disable", "input-timer-status",
    "set-average", "average-status", "set-cr-led", "cr-led-status",
    "current-slow-rise-enable", "current-slow-rise-disable", "current-slow-rise-status",
    "trigger-configure", "trigger-status",
})


PRODUCT_POWERED_MEASUREMENT_MAX_SAMPLES = 1_000_000
PRODUCT_POWERED_MEASUREMENT_REQUIRES_END = False
PRODUCT_POWERED_MEASUREMENT_CSV = frozenset({"automatic", "maintain"})


def validate_measurement_end(command, settings, max_samples, *, requires_end=True):
    if "count" in settings and settings["count"] > max_samples:
        raise LoadError("argument_error", f"count must be an integer from 1 to {max_samples}.")
    if requires_end and (settings.get("manual_stop") or
                         (command == "measure-until" and "timeout_s" not in settings)):
        raise LoadError("unsupported_live_scope", "LIVE measurement with Input ON requires a count, duration or timeout.",
                        reason="measurement_end_required")


def validate_product_powered_measurement(command, settings):
    input_control = settings.get("input_control", "maintain")
    if "csv" in settings and input_control not in PRODUCT_POWERED_MEASUREMENT_CSV:
        raise LoadError("unsupported_live_scope", "Automatic LIVE measurement does not support CSV.")
    validate_measurement_end(command, settings, PRODUCT_POWERED_MEASUREMENT_MAX_SAMPLES,
                             requires_end=PRODUCT_POWERED_MEASUREMENT_REQUIRES_END)


CONTRIBUTOR_CURRENT = Decimal("0.1")
CONTRIBUTOR_CAPACITY = Decimal("0.00010")
CONTRIBUTOR_VOLTAGE = Decimal("4.5")
CONTRIBUTOR_INTERVAL = Decimal("0.5")
CONTRIBUTOR_TIMED_SECONDS = 5
CONTRIBUTOR_DISCHARGE_SECONDS = 6
CONTRIBUTOR_MAX_ON_SECONDS = 10
CONTRIBUTOR_SOURCE_VOLTAGE_V = 5
CONTRIBUTOR_SOURCE_CURRENT_LIMIT_A = Decimal("0.8")

def use_product_control(command, contributor_scope, explicit_serial):
    # The explicit-serial standalone path retains its own scope checks.
    return contributor_scope is None and explicit_serial is None and command in PRODUCT_LIVE_COMMANDS


def validate_sequence_trial(loops, steps):
    """Limit contributor validation to the four bounded script trials."""
    setups = (
        ("set-cc", {"current": Decimal("0.1"), "range": "low"}),
        ("set-cv", {"voltage": Decimal("3"), "range": "low"}),
        ("set-cr", {"resistance": Decimal("1000"), "range": "high"}),
        ("set-cw", {"power": Decimal("0.10")}),
    )
    trial_steps = [
        ("input-on", {}), ("input-state", {}), ("wait", {"seconds": Decimal("0.25")}),
        ("measure", {}), ("input-off", {}), ("input-state", {}),
    ]
    if loops != 1 or steps[0] not in setups or steps[1:] != trial_steps:
        raise LoadError("unsupported_live_scope",
                        "Sequence hardware validation permits only the four fixed trials from live-cli-check.ps1.")


def _contributor_cc_settings(command):
    """Return the exact settings of the existing CC validation trials."""
    expected = {"current": CONTRIBUTOR_CURRENT, "range": "low"}
    if command == "cc-timed-load":
        expected["duration_s"] = CONTRIBUTOR_TIMED_SECONDS
    else:
        expected.update(cutoff_voltage=CONTRIBUTOR_VOLTAGE, cutoff_capacity_ah=CONTRIBUTOR_CAPACITY,
                        interval_s=CONTRIBUTOR_INTERVAL, timeout_s=CONTRIBUTOR_DISCHARGE_SECONDS)
    return expected


def validate_contributor_cc_workflow(command, settings, mode):
    expected = _contributor_cc_settings(command)
    if ((command == "cc-timed-load" and
         (settings.get("interval_s", Decimal(1)) != Decimal(1)
          or ("csv" in settings and "interval_s" not in settings)))
            or any(settings.get(key) != value for key, value in expected.items())):
        raise LoadError("unsupported_live_scope", "Use the physically validated bounded CC settings.")
    if mode == "live" and not settings.get("confirm_input_on"):
        raise LoadError("confirmation_required",
                        f"Confirm the {CONTRIBUTOR_SOURCE_VOLTAGE_V} V, "
                        f"{CONTRIBUTOR_SOURCE_CURRENT_LIMIT_A} A limited source and independent "
                        f"{CONTRIBUTOR_MAX_ON_SECONDS} s cutoff.")


def validate_contributor_automatic_workflow(settings, mode):
    # The contributor uses the existing 5 V / 0.8 A source and 10 s independent
    # cutoff. The requested observation must fit within a five-second ON window.
    window = settings.get("duration_s", settings.get("timeout_s"))
    if window is None:
        window = settings["interval_s"] * settings["count"]
    if window > CONTRIBUTOR_TIMED_SECONDS or settings["interval_s"] < CONTRIBUTOR_INTERVAL:
        raise LoadError("unsupported_live_scope", "Automatic validation requires a bounded five-second observation.")
    if mode == "live" and not settings.get("confirm_input_on"):
        raise LoadError("confirmation_required", "Confirm the limited source and independent hardware cutoff.")


def validate_powered_maintain(command, settings, *, contributor, mode):
    if (not contributor or command not in ("measure-log", "measure-until")
            or settings.get("input_control") != "maintain"):
        raise LoadError("unsupported_live_scope", "Maintain-ON trial is contributor-only.")
    # Only the two fixed, short script cases may use the powered envelope.
    # The normal CSV path validation applies; output selection does not change the load settings.
    expected = ({"interval_s": Decimal("0.5"), "count": 2} if command == "measure-log"
                else {"interval_s": Decimal("0.5"), "metric": "current", "operator": "ge",
                      "threshold": Decimal("0.09"), "timeout_s": Decimal(2),
                      "window_size": 1, "match_ratio": 100})
    if {key: value for key, value in settings.items()
            if key not in {"input_control", "confirm_input_on", "csv"}} != expected:
        raise LoadError("unsupported_live_scope", "Maintain-ON trial requires the exact bounded settings.")
    validate_contributor_automatic_workflow(settings, mode)
