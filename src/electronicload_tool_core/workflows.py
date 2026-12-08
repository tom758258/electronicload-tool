"""Bounded measurement and fixed-CC workflows."""

import csv
import math
import operator
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import TIMEOUT_MAX
from time import monotonic, monotonic_ns, sleep

from . import control, support_policy
from .errors import LoadError, WorkflowDeadlineExceeded
from .native_control import sequence_fixed_setup, sequence_input_on
from .identity import MODEL_ID, parse_identity
from .readonly import BASIC_MEASUREMENTS, QUERIES, read_measurement
from .simulator import ControlSimulator
from .support_policy import (
    CONTRIBUTOR_CURRENT, CONTRIBUTOR_MAX_ON_SECONDS, CONTRIBUTOR_TIMED_SECONDS,
    validate_contributor_automatic_workflow, validate_contributor_cc_workflow, validate_powered_maintain,
)
from .workflow_csv import PoweredMeasurementCsv, open_csv
from .visa import (open_request_session, open_session, product_serial_options, require_trusted_session,
                   validate_request_connection)

CONTRIBUTOR_SCOPE = "workflow"
MEASUREMENT_COMMANDS = ("measure-log", "measure-until")
CC_COMMANDS = ("cc-timed-load", "cc-discharge")
CC_OPTIONS = ("range", "confirm_input_on")
INPUT_CONTROLS = ("maintain", "automatic")
MEASUREMENT_OPTIONS = ("input_control", "confirm_input_on", "csv")
ARGUMENTS = {
    "measure-log": (("interval_s",), ("count", "duration_s", "manual_stop", *MEASUREMENT_OPTIONS)),
    "measure-until": (("interval_s", "metric", "operator", "threshold"),
                      ("timeout_s", "window_size", "match_ratio", *MEASUREMENT_OPTIONS)),
    "cc-timed-load": (("current", "duration_s"), (*CC_OPTIONS, "interval_s", "csv")),
    "cc-discharge": (("current", "cutoff_voltage", "timeout_s"),
                     (*CC_OPTIONS, "interval_s", "cutoff_capacity_ah", "csv")),
}
COMMANDS = tuple(ARGUMENTS)
OPERATORS = {"lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge}
MAX_INTERVAL = 3600
MIN_INTERVAL = Decimal("0.001")
MAX_SAMPLES = 10_000
MAX_MEASUREMENT_SAMPLES = 1_000_000
MAX_RETAINED_MEASUREMENT_SAMPLES = 10_000
MAX_WINDOW_SIZE = 1_000
MAX_MATCH_RATIO = 100
DEFAULT_WINDOW_SIZE = 1
DEFAULT_MATCH_RATIO = 100
UNTRUSTED = {"query_failed", "write_failed", "invalid_response", "invalid_range_readback",
             "invalid_identity", "identity_mismatch", "trace_session_untrusted"}
WORKFLOW_IO_TIMEOUT_MS = 500
CURRENT_EVIDENCE_INTERVAL_S = Decimal("0.5")
# The contributor accepts sampled current evidence, not a continuous external trace.
CURRENT_TOLERANCE = Decimal("0.01")
CURRENT_SAMPLE_GAP_S = 1.0
CURRENT_FIRST_SAMPLE_S = 2.0


class _BoundedCCSession:
    """Limit physical Workflow I/O once the CC Input ON write is dispatched."""

    def __init__(self, session, *, trial=False):
        self.session = session
        self.trial = trial
        self.deadline = None
        self.on_dispatch = None
        self.off_write_started_ns = None
        self.off_reply_received_ns = None
        self.timeout_ms = None
        self.sample_deadline = None

    def arm(self, on_dispatch):
        self.session.timeout = self.timeout_ms = WORKFLOW_IO_TIMEOUT_MS
        self.on_dispatch = on_dispatch

    def _budget(self, *, query=False):
        if self.timeout_ms is None:
            return
        timeout_ms = WORKFLOW_IO_TIMEOUT_MS
        deadlines = [value for value in (self.deadline, self.sample_deadline) if value is not None]
        if deadlines:
            remaining = min(deadlines) - monotonic()
            # A VISA query can include a write, the configured delay and a read.
            travel = ((remaining - self.session.query_delay) / 2 if query else remaining)
            if travel < 0.001:
                raise WorkflowDeadlineExceeded()
            timeout_ms = min(timeout_ms, int(travel * 1000))
        if timeout_ms != self.timeout_ms:
            self.session.timeout = self.timeout_ms = timeout_ms

    def query(self, command):
        self._budget(query=True)
        response = self.session.query(command)
        if (self.off_write_started_ns is not None and command == "INP:STAT?"
                and str(response).strip() == "0"):
            # Record the received OFF reply, even if Core rejects it as late.
            # This is diagnostic evidence, never an accepted OFF confirmation.
            self.off_reply_received_ns = monotonic_ns()
        return response

    def write(self, command):
        if command == "INP ON" and self.on_dispatch is not None:
            started_ns = monotonic_ns()
            if self.trial:
                self.deadline = started_ns / 1e9 + CONTRIBUTOR_MAX_ON_SECONDS
            self.on_dispatch(started_ns)
            self.on_dispatch = None
        else:
            self._budget()
            if command == "INP OFF" and self.timeout_ms is not None and self.on_dispatch is None:
                self.off_write_started_ns = monotonic_ns()
        return self.session.write(command)


def product_workflow_confirmation():
    """Require operator confirmation of suitable conditions, not fixture values."""
    return {"source_voltage_v": None, "source_current_limit_a": None, "independent_cutoff_s": None}


def measurement_options(command):
    """Measurement parameters and limits shared by plans and adapter capabilities."""
    if command not in MEASUREMENT_COMMANDS:
        return {}
    options = {
        "max_samples": MAX_MEASUREMENT_SAMPLES,
        "restricted_max_samples": support_policy.PRODUCT_POWERED_MEASUREMENT_MAX_SAMPLES,
        "live_input_on": {
            "requires_end": support_policy.PRODUCT_POWERED_MEASUREMENT_REQUIRES_END,
            "csv_input_controls": sorted(support_policy.PRODUCT_POWERED_MEASUREMENT_CSV),
        },
        "max_retained_samples": MAX_RETAINED_MEASUREMENT_SAMPLES,
    }
    if command == "measure-log":
        options["end_conditions"] = ["count", "duration_s", "manual_stop"]
    else:
        options.update(timeout_optional=True,
                       window_size={"min": 1, "max": MAX_WINDOW_SIZE, "default": DEFAULT_WINDOW_SIZE},
                       match_ratio={"min": 1, "max": MAX_MATCH_RATIO, "default": DEFAULT_MATCH_RATIO})
    return options


def _validate_integer(settings, field, maximum):
    value = settings[field]
    if type(value) is not int or not 1 <= value <= maximum:
        raise LoadError("argument_error", f"{field} must be an integer from 1 to {maximum}.")


def _condition_summary(settings):
    size, ratio = settings["window_size"], settings["match_ratio"]
    return {"window_size": size, "window_sample_count": 0, "matched_sample_count": 0,
            "required_match_count": (size * ratio + 99) // 100, "match_ratio": ratio,
            "observed_match_ratio": None}


def requires_input_on(command, settings):
    return command in CC_COMMANDS or settings.get("input_control") == "automatic"


def _number(value, field):
    if type(value) in (int, float, Decimal):
        number = Decimal(str(value)) if type(value) is float else Decimal(value)
        if number.is_finite() and math.isfinite(float(number)):
            return number
    raise LoadError("argument_error", f"{field} must be a finite number.")


def validate_arguments(command, arguments, *, mode):
    """Validate everything that does not depend on the simulator or filesystem."""
    if command not in ARGUMENTS or mode not in ("live", "dry-run", "simulate"):
        raise LoadError("argument_error", "Unknown Workflow command or mode.")
    required, optional = ARGUMENTS[command]
    if (not isinstance(arguments, dict) or not set(required) <= arguments.keys()
            or arguments.keys() - set(required) - set(optional)):
        raise LoadError("argument_error", f"Supply the supported arguments for {command}.")
    settings = dict(arguments)
    if "csv" in settings:
        path = settings["csv"]
        if not isinstance(path, str) or not path.strip() or "\0" in path:
            raise LoadError("argument_error", "CSV requires a non-empty file path.")
    for field in ("current", "interval_s", "threshold", "duration_s", "timeout_s",
                  "cutoff_voltage", "cutoff_capacity_ah"):
        if field in settings:
            settings[field] = _number(settings[field], field)
    if command == "cc-discharge":
        settings.setdefault("interval_s", Decimal(1))
        if not 0 < settings["cutoff_voltage"] <= control.CV_RANGE_LIMITS["high"]:
            raise LoadError("argument_error", "Cutoff voltage must be greater than zero and within the model limit.")
        if "cutoff_capacity_ah" in settings and settings["cutoff_capacity_ah"] <= 0:
            raise LoadError("argument_error", "Capacity cutoff must be positive.")
    if command == "measure-until":
        for field, choices in (("metric", BASIC_MEASUREMENTS), ("operator", OPERATORS)):
            if not isinstance(settings[field], str) or settings[field] not in choices:
                raise LoadError("argument_error", f"{field} must be one of {', '.join(choices)}.")
        settings.setdefault("window_size", DEFAULT_WINDOW_SIZE)
        settings.setdefault("match_ratio", DEFAULT_MATCH_RATIO)
        _validate_integer(settings, "window_size", MAX_WINDOW_SIZE)
        _validate_integer(settings, "match_ratio", MAX_MATCH_RATIO)
    for field in ("timeout_s", "duration_s"):
        if field in settings and settings[field] <= 0:
            raise LoadError("argument_error", f"{field} must be positive.")
    if "interval_s" in settings:
        interval = settings["interval_s"]
        if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
            raise LoadError("argument_error", f"interval_s must be from {MIN_INTERVAL} to {MAX_INTERVAL} seconds.")
    if command == "measure-log":
        manual = settings.get("manual_stop", False)
        if type(manual) is not bool:
            raise LoadError("argument_error", "manual_stop must be a boolean.")
        if sum(("count" in settings, "duration_s" in settings, manual)) != 1:
            raise LoadError("argument_error", "Supply exactly one of count, duration_s or manual_stop.")
        if "count" in settings:
            _validate_integer(settings, "count", MAX_MEASUREMENT_SAMPLES)
    if command in MEASUREMENT_COMMANDS:
        input_control = settings.get("input_control", "maintain")
        if input_control not in INPUT_CONTROLS:
            raise LoadError("argument_error", "Input control must be maintain or automatic.")
        if type(settings.get("confirm_input_on", False)) is not bool:
            raise LoadError("argument_error", "confirm_input_on must be a boolean.")
        if input_control == "automatic" and mode == "simulate" and not settings.get("confirm_input_on"):
            raise LoadError("confirmation_required", "Workflow Input ON requires explicit run confirmation.")
    if command in CC_COMMANDS:
        if settings["current"] <= 0:
            raise LoadError("argument_error", "Load current must be positive.")
        settings["range"] = control.resolve_fixed_range(
            "set-cc", settings["current"], settings.get("range", "auto")
        )
        confirmed = settings.get("confirm_input_on", False)
        if type(confirmed) is not bool:
            raise LoadError("argument_error", "confirm_input_on must be a boolean.")
        if mode == "simulate" and not confirmed:
            raise LoadError("confirmation_required", "Workflow Input ON requires explicit run confirmation.")
    return settings


def validate_product_arguments(command, arguments, *, mode):
    """Validate Product arguments and authorized LIVE combinations without I/O."""
    settings = validate_arguments(command, arguments, mode=mode)
    if mode == "live" and requires_input_on(command, settings):
        if not settings.get("confirm_input_on"):
            raise LoadError("confirmation_required", "Confirm the source, DUT and independent hardware cutoff.")
        if command in MEASUREMENT_COMMANDS:
            support_policy.validate_product_powered_measurement(command, settings)
        if command == "cc-timed-load" and "csv" in settings and "interval_s" not in settings:
            raise LoadError("argument_error", "Timed Load CSV requires an explicit sampling interval.")
    return settings


def _check_stop(stop):
    if stop is not None and stop.is_set():
        raise LoadError("stopping", "Workflow was stopped.", 3)


def _wait(stop, seconds):
    if stop is None:
        # Console Ctrl+C can interrupt sleep on Windows Python versions whose locks cannot.
        sleep(seconds)
    else:
        stop.wait(seconds)
    _check_stop(stop)


def _sample(session, quantities):
    try:
        return read_measurement(session, "measure", quantities=quantities)
    except KeyboardInterrupt as exc:
        raise LoadError("interrupted", "Workflow measurement was interrupted.", 3,
                        communication_untrusted=True) from exc


def _measure(session, command, settings, quantities, stop, result, record_row, *,
             load_started=None, sample_limit=MAX_SAMPLES, check_output=None):
    started = monotonic()
    time_limit = settings.get("duration_s", settings.get("timeout_s"))
    time_origin = started if load_started is None else load_started
    deadline = time_origin + float(time_limit) if time_limit is not None else math.inf
    if (load_started is not None and settings.get("input_control") == "automatic"
            and isinstance(session, _BoundedCCSession) and session.trial):
        deadline = min(deadline, load_started + CONTRIBUTOR_TIMED_SECONDS)
    interval = float(settings["interval_s"])
    tick = 0
    discharge = command == "cc-discharge"
    ampere_seconds = Decimal(0)
    cutoff_ah = settings.get("cutoff_capacity_ah")
    cutoff_ampere_seconds = cutoff_ah * 3600 if cutoff_ah is not None else None
    previous_time = previous_current = None
    if command == "measure-until":
        condition = result.get("condition_evaluation")
        if condition is None:
            condition = result["condition_evaluation"] = _condition_summary(settings)
        window = deque(maxlen=settings["window_size"])
        matches = 0
        compare = OPERATORS[settings["operator"]]
        field = BASIC_MEASUREMENTS[settings["metric"]][0]
    while True:
        due = started + tick * interval
        wake = min(due, deadline)
        if check_output is not None:
            # Check the writer during long intervals without changing sample due times.
            while wake - monotonic() > 0.1:
                check_output()
                _wait(stop, 0.1)
            check_output()
        _wait(stop, max(0, wake - monotonic()))
        if monotonic() >= deadline:
            break
        cutoff_reason = None
        if discharge:
            reading = {}
            sampled = None
            # Check each cutoff before asking for the next measurement.
            for quantity in quantities:
                if monotonic() >= deadline or (stop is not None and stop.is_set()):
                    break
                values = _sample(session, (quantity,))
                observed = monotonic()
                if observed >= deadline:
                    break
                reading.update(values)
                sampled = observed
                if quantity == "voltage" and Decimal(str(values["voltage_v"])) <= settings["cutoff_voltage"]:
                    cutoff_reason = "voltage_cutoff"
                    break
                if quantity == "current":
                    current = Decimal(str(values["current_a"]))
                    if load_started is not None:
                        current_matches = abs(current - settings["current"]) <= CURRENT_TOLERANCE
                        state = read_measurement(session, "input-state")["input_state"] if current_matches else None
                        if not current_matches or state != "ON":
                            # Rejected evidence does not count toward samples or capacity.
                            result["failed_measurement"] = {
                                **reading, **({"input_state": state} if state is not None else {})}
                            raise LoadError("workflow_load_unconfirmed", "Discharge current or Input ON was lost.", 3)
                        if monotonic() >= deadline:
                            raise LoadError("workflow_timeout", "Discharge sample exceeded its deadline.", 3)
                    if previous_time is not None:
                        elapsed = Decimal(str(observed - previous_time))
                        ampere_seconds += (previous_current + current) * elapsed / 2
                    previous_time, previous_current = observed, current
                    if cutoff_ampere_seconds is not None and ampere_seconds >= cutoff_ampere_seconds:
                        cutoff_reason = "capacity_cutoff"
                        break
        else:
            reading = _sample(session, quantities)
            sampled = monotonic()
            if sampled >= deadline:
                sampled = None
        if sampled is None:
            _check_stop(stop)
            break
        if discharge:
            capacity_ah = float(ampere_seconds / 3600)
            if not math.isfinite(capacity_ah):
                raise LoadError("capacity_overflow", "Integrated capacity exceeds the numeric range.", 3)
            result["capacity_ah"] = capacity_ah
        result["sample_count"] += 1
        result["last_measurement"] = reading
        if command == "measure-until":
            if len(window) == window.maxlen:
                matches -= window[0]
            matched = compare(Decimal(str(reading[field])), settings["threshold"])
            window.append(matched)
            matches += matched
            condition.update(window_sample_count=len(window), matched_sample_count=matches,
                             observed_match_ratio=100 * matches / len(window))
        if record_row is not None:
            record_row({"sample_index": result["sample_count"], "elapsed_s": sampled - started,
                        **reading, **({"capacity_ah": result["capacity_ah"]} if discharge else {})})
        # A recorded final read-only sample establishes completion even if
        # Stop arrives before the next iteration. Powered discharge keeps its
        # existing Stop/cutoff precedence and OFF cleanup.
        if not discharge:
            if command == "measure-log" and result["sample_count"] == settings.get("count"):
                return "completed"
            if (command == "measure-until" and len(window) == window.maxlen
                    and matches >= condition["required_match_count"]):
                return "condition_met"
            if result["sample_count"] == sample_limit:
                return "sample_limit_reached"
        _check_stop(stop)
        if cutoff_reason is not None:
            return cutoff_reason
        if discharge and result["sample_count"] == MAX_SAMPLES:
            return "sample_limit_reached"
        # Missed intervals are skipped to keep the sampling cadence without catch-up bursts.
        tick = max(tick + 1, math.floor((monotonic() - started) / interval) + 1)
    if "duration_s" in settings:
        return "duration_elapsed"
    raise LoadError("workflow_timeout", "Workflow reached its time limit.", 3)


def _run_cc(session, settings, stop, result, run_load, *, on_write_started=None, execution_evidence=None):
    cleanup = result["cleanup"]
    setup_in_progress = True
    initial_off = False
    remote_attempted = False
    failure = None
    timed = isinstance(session, _BoundedCCSession)

    def observe(state, *, terminal=False):
        result["input_state"] = state
        if execution_evidence is not None and state in {"ON", "OFF"}:
            execution_evidence["input_observation"] = {
                "state": state, "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "terminal": terminal,
            }

    def remote_attempt():
        nonlocal remote_attempted
        _check_stop(stop)
        remote_attempted = True
        observe("UNKNOWN")

    def dispatched(started_ns):
        cleanup["required"] = True
        observe("UNKNOWN")
        result["on_write_started_ns"] = started_ns
        if on_write_started is not None:
            on_write_started(started_ns)

    def input_on_attempt():
        _check_stop(stop)
        if timed:
            session.arm(dispatched)
            _check_stop(stop)
        else:
            cleanup["required"] = True
            observe("UNKNOWN")

    try:
        _check_stop(stop)
        if execution_evidence is not None:
            execution_evidence["started"] = True
        require_trusted_session(session.session if timed else session)
        parse_identity(control._query(session, "*IDN?"))
        initial_state = read_measurement(session, "input-state")["input_state"]
        observe(initial_state, terminal=initial_state != "OFF")
        if result["input_state"] != "OFF":
            raise LoadError("input_not_off", "Switch off the load before starting the Workflow.")
        initial_off = True
        # The established Sequence setup verifies Fixed CC and its interlocks before Input ON.
        if timed:
            control._fixed_setup_guard(session, stop, fixed_only=True, on_input_state=observe)
            if control._check_mode_change(session):
                raise LoadError("unsafe_mode", "Disable CR-LED before CC Workflow setup.")
        cutoff = settings.get("cutoff_voltage")
        if cutoff is not None:
            result["initial_voltage_v"] = _sample(session, ("voltage",))["voltage_v"]
            _check_stop(stop)
        if cutoff is not None and Decimal(str(result["initial_voltage_v"])) <= cutoff:
            result["stop_reason"] = "voltage_cutoff"
        else:
            if settings.get("input_control") == "automatic":
                existing = control._settings(session, allow_cv=not timed, allow_cr=not timed, allow_cw=not timed)
                control._check_settings(session, existing)
                if timed and session.trial and (existing["function"] not in {"CURR", "CURRENT"}
                              or existing["range"] != "low"
                              or Decimal(str(existing["current_a"])) != CONTRIBUTOR_CURRENT):
                    raise LoadError("unsupported_live_scope", "Automatic validation requires existing Fixed CC Low 0.1 A.")
                functions = {
                    "CURR": ("cc", "current", "current_a"), "CURRENT": ("cc", "current", "current_a"),
                    "VOLT": ("cv", "voltage", "voltage_v"), "VOLTAGE": ("cv", "voltage", "voltage_v"),
                    "RES": ("cr", "resistance", "resistance_ohm"), "RESISTANCE": ("cr", "resistance", "resistance_ohm"),
                    "POW": ("cw", "power", "power_w"), "POWER": ("cw", "power", "power_w"),
                }
                function, field, readback = functions[existing["function"]]
                expected = {field: Decimal(str(existing[readback]))}
                if "range" in existing:
                    expected["range"] = existing["range"]
                setup = ("set-" + function, expected)
            else:
                cc = {"current": settings["current"], "range": settings["range"]}
                setup = ("set-cc", cc)
                sequence_fixed_setup(session, *setup, stop, on_remote_attempt=remote_attempt,
                                     on_input_state=observe)
                remote_attempted = False
            sequence_input_on(session, setup, stop, on_attempt=input_on_attempt,
                              on_remote_attempt=remote_attempt, on_input_state=observe)
            observe("ON")
            setup_in_progress = False
            if timed:
                _check_stop(stop)
            result["stop_reason"] = run_load()
    except LoadError as exc:
        failure = LoadError("stopping", str(exc), 3, **exc.details) if exc.code == "stopping" else exc
    except KeyboardInterrupt:
        failure = LoadError("interrupted", "Workflow was interrupted.", 3,
                            communication_untrusted=setup_in_progress)
    except Exception as exc:
        failure = LoadError("execution_failed", "Workflow execution failed.", 3,
                            exception_type=type(exc).__name__)
    if failure and (failure.code in UNTRUSTED or failure.details.get("communication_untrusted")):
        observe("UNKNOWN")
        cleanup["reason"] = "session_untrusted"
    elif cleanup["required"]:
        cleanup["attempted"] = True
        try:
            observe(control._turn_input_off(session)["input_state"], terminal=True)
            if timed:
                off_confirmed_ns = monotonic_ns()
                if (session.trial and
                        off_confirmed_ns - result["on_write_started_ns"] > CONTRIBUTOR_MAX_ON_SECONDS * 10**9):
                    raise LoadError("workflow_timeout", "Input OFF was confirmed after the maximum loading time.", 3)
                result.update(off_write_started_ns=session.off_write_started_ns, off_confirmed_ns=off_confirmed_ns)
        except (Exception, KeyboardInterrupt) as exc:
            if timed and session.off_write_started_ns is not None:
                result["off_write_started_ns"] = session.off_write_started_ns
                if session.off_reply_received_ns is not None:
                    result["off_reply_received_ns"] = session.off_reply_received_ns
            observe("UNKNOWN")
            if isinstance(exc, LoadError):
                cleanup["error"] = exc.as_dict()
            elif isinstance(exc, KeyboardInterrupt):
                cleanup["error"] = {"code": "interrupted", "message": "OFF cleanup was interrupted."}
            else:
                cleanup["error"] = LoadError("execution_failed", "OFF cleanup failed.", 3,
                                             exception_type=type(exc).__name__).as_dict()
    cleanup["off_confirmed"] = result["input_state"] == "OFF"
    if not cleanup["off_confirmed"] and (
        cleanup["required"] or remote_attempted or initial_off or "reason" in cleanup
    ):
        state = "Input is ON." if result["input_state"] == "ON" else "Input OFF is unconfirmed."
        raise LoadError("workflow_cleanup_unconfirmed", f"{state} Independently switch off the load now.",
                        3, manual_action_required=True,
                        original_error=failure.as_dict() if failure else None)
    if failure:
        raise failure


def _wait_load(stop, duration_s):
    remaining = float(duration_s)
    deadline = monotonic() + remaining
    # Leave headroom for the platform timer's absolute-deadline conversion.
    wait_chunk = TIMEOUT_MAX / 2
    while remaining > wait_chunk:
        _wait(stop, wait_chunk)
        remaining = deadline - monotonic()
    _wait(stop, max(0, remaining))
    return "duration_elapsed"


def _timed_current_samples(session, stop, result, start_ns, settings, record_row):
    deadline_ns = start_ns + int(settings["duration_s"] * 10**9)
    samples = result["current_samples"]
    gap_ns = int(CURRENT_SAMPLE_GAP_S * 10**9)
    first_ns = int(CURRENT_FIRST_SAMPLE_S * 10**9)
    session.sample_deadline = deadline_ns / 1e9
    next_measure_ns = start_ns
    collect_full = "interval_s" in settings
    try:
        # Never start a final query after the authorized OFF schedule.
        # Query intervals are evidence bounds, not exact physical sample times.
        minimum_query_ns = int(max(0.05, 2 * session.session.query_delay + 0.05) * 1e9)
        while deadline_ns - monotonic_ns() > minimum_query_ns:
            _check_stop(stop)
            sample_started_ns = monotonic_ns()
            current = _sample(session, ("current",))["current_a"]
            input_started_ns = monotonic_ns()
            state = read_measurement(session, "input-state")["input_state"]
            completed_ns = monotonic_ns()
            elapsed_ns = completed_ns - start_ns
            previous = samples[-1] if samples else None
            evidence = {"sample_started_ns": sample_started_ns, "input_query_started_ns": input_started_ns,
                        "sample_completed_ns": completed_ns, "elapsed_s": elapsed_ns / 1e9,
                        "current_a": current, "input_state": state}
            # Keep retained evidence bounded on long runs, including the last sample.
            if len(samples) == MAX_SAMPLES:
                samples[-1] = evidence
            else:
                samples.append(evidence)
            if (completed_ns >= deadline_ns or state != "ON"
                    or abs(Decimal(str(current)) - settings["current"]) > CURRENT_TOLERANCE):
                raise LoadError("workflow_load_unconfirmed", "Timed Load lost current or Input ON.", 3)
            if (previous is None and elapsed_ns > first_ns
                    or input_started_ns - sample_started_ns > gap_ns
                    or completed_ns - input_started_ns > gap_ns
                    or previous is not None and (
                        input_started_ns - previous["sample_started_ns"] > gap_ns
                        or completed_ns - previous["input_query_started_ns"] > gap_ns)):
                raise LoadError("workflow_load_unconfirmed", "Timed Load sample coverage is insufficient.", 3)
            if not collect_full:
                reading = {"current_a": current}
            else:
                reading = None
                # Keep the next mandatory evidence pair inside its existing
                # one-second coverage bound. Optional reads use a smaller budget
                # and never run at the scheduled OFF boundary.
                extra_deadline = min(deadline_ns - 200_000_000, sample_started_ns + 800_000_000)
                reserve = int((session.session.query_delay + 0.05) * 1e9)
                if (result["sample_count"] < MAX_SAMPLES and sample_started_ns >= next_measure_ns and
                        extra_deadline - monotonic_ns() > 2 * reserve):
                    session.sample_deadline = (extra_deadline - reserve) / 1e9
                    voltage = _sample(session, ("voltage",))
                    session.sample_deadline = extra_deadline / 1e9
                    if extra_deadline - monotonic_ns() > reserve:
                        reading = {**voltage, "current_a": current, **_sample(session, ("power",))}
                        if monotonic_ns() >= extra_deadline:
                            reading = None
                    session.sample_deadline = deadline_ns / 1e9
                    if reading is not None:
                        next_measure_ns = sample_started_ns + int(settings["interval_s"] * 10**9)
            if reading is not None and result["sample_count"] < MAX_SAMPLES:
                result["sample_count"] += 1
                result["last_measurement"] = reading
                record_row({"sample_index": result["sample_count"],
                            "elapsed_s": (monotonic_ns() - start_ns) / 1e9, **reading})
            # The current/ON evidence cadence is separate from the requested V/A/W interval.
            now_ns = monotonic_ns()
            wait_ns = max(0, int(CURRENT_EVIDENCE_INTERVAL_S * 10**9) - (now_ns - sample_started_ns))
            if deadline_ns - now_ns <= wait_ns + minimum_query_ns:
                break
            if wait_ns:
                _wait(stop, wait_ns / 1e9)
        if len(samples) < 2 or deadline_ns - samples[-1]["sample_started_ns"] > gap_ns:
            raise LoadError("workflow_load_unconfirmed", "Timed Load final sample is too far from scheduled OFF.", 3)
    finally:
        session.sample_deadline = None
    while (remaining_ns := deadline_ns - monotonic_ns()) > 0:
        _wait(stop, remaining_ns / 1e9)
    _check_stop(stop)
    if collect_full and not result["sample_count"]:
        raise LoadError("workflow_load_unconfirmed", "No complete timed V/A/W sample fit the loading deadline.", 3)
    return "duration_elapsed"


def _run(session, command, settings, stop, result, quantities, record_row, *, require_input_off=False,
         on_write_started=None, trial=False, execution_evidence=None, allow_existing_on=False,
         sample_limit=MAX_SAMPLES, check_output=None):
    if requires_input_on(command, settings):
        if require_input_off:
            session = _BoundedCCSession(session, trial=trial)

        def run_load():
            start = result["on_write_started_ns"] / 1e9 if require_input_off else None
            if command == "cc-timed-load":
                if start is not None:
                    return _timed_current_samples(session, stop, result, result["on_write_started_ns"],
                                                  settings, record_row)
                end = monotonic() + float(settings["duration_s"])
                reason = _measure(session, command, settings, quantities, stop, result, record_row)
                if reason == "sample_limit_reached":
                    result["sample_limit_reached"] = True
                    _wait_load(stop, max(0, end - monotonic()))
                return "duration_elapsed"
            if start is not None and (settings.get("input_control") == "automatic"
                                      or (command == "cc-discharge" and not trial)):
                limit = settings.get("duration_s", settings.get("timeout_s"))
                if trial:
                    limit = CONTRIBUTOR_TIMED_SECONDS
                session.sample_deadline = start + float(limit) if limit is not None else None
                try:
                    return _measure(session, command, settings, quantities, stop, result, record_row,
                                    load_started=start, sample_limit=sample_limit, check_output=check_output)
                finally:
                    session.sample_deadline = None
            return _measure(session, command, settings, quantities, stop, result, record_row,
                            load_started=start, sample_limit=sample_limit, check_output=check_output)

        _run_cc(session, settings, stop, result, run_load, on_write_started=on_write_started,
                execution_evidence=execution_evidence)
        if require_input_off and command == "cc-timed-load":
            off_ns = result["off_write_started_ns"]
            final_sample = result["current_samples"][-1]
            tail_ns = off_ns - final_sample["sample_started_ns"]
            result["load_evidence_tail_ns"] = tail_ns
            if (off_ns < result["on_write_started_ns"] + int(settings["duration_s"] * 10**9)
                    or off_ns < final_sample["sample_completed_ns"]
                    or tail_ns > int(CURRENT_SAMPLE_GAP_S * 10**9)):
                raise LoadError("workflow_load_unconfirmed", "OFF schedule or final sample coverage is insufficient.", 3)
            # Contributor functional acceptance: schedule plus bounded
            # instrument samples, not proof of uninterrupted physical load.
            result["load_duration_confirmed"] = True
            result["load_evidence_resolution_ns"] = int(CURRENT_SAMPLE_GAP_S * 10**9)
            result["measured_current_a"] = final_sample["current_a"]
        if (require_input_off and trial and command == "cc-discharge"
                and result["stop_reason"] != "capacity_cutoff"):
            raise LoadError("capacity_cutoff_unconfirmed", "Contributor discharge did not reach the capacity cutoff.", 3)
    else:
        _check_stop(stop)
        if execution_evidence is not None:
            execution_evidence["started"] = True
        require_trusted_session(session)
        parse_identity(control._query(session, "*IDN?"))
        if require_input_off:
            result.update(read_measurement(session, "input-state"))
            if result["input_state"] != "OFF" and not allow_existing_on:
                raise LoadError("input_not_off", "Input must be confirmed OFF before Workflow sampling.")
            if result["input_state"] == "ON" and not trial:
                support_policy.validate_product_powered_measurement(command, settings)
                sample_limit = min(sample_limit, support_policy.PRODUCT_POWERED_MEASUREMENT_MAX_SAMPLES)
        result["stop_reason"] = _measure(session, command, settings, quantities, stop, result, record_row,
                                         sample_limit=sample_limit, check_output=check_output)


def execute(command, *, mode="live", arguments, model_id=MODEL_ID, backend="system",
            resource=None, simulator=None, stop=None, hardware_validation=None, asrl=None,
            on_write_started=None, execution_evidence=None, on_sample=None, on_progress=None,
            powered_observation=None):
    maintain_on_trial = powered_observation is not None
    contributor = hardware_validation == CONTRIBUTOR_SCOPE
    settings = (validate_arguments(command, arguments, mode=mode) if contributor
                else validate_product_arguments(command, arguments, mode=mode))
    if model_id != MODEL_ID:
        raise LoadError("unsupported_model", "The requested model profile is not registered.")
    if hardware_validation is not None and (not contributor or mode == "simulate" or simulator is not None):
        raise LoadError("argument_error", "Workflow contributor validation accepts only live or dry-run.")
    if hardware_validation is None and asrl is not None:
        raise LoadError("argument_error", "Explicit serial overrides require the contributor scope.")
    if not contributor:
        asrl = product_serial_options(resource, mode)
    validate_request_connection(resource, backend, mode=mode, asrl=asrl, allowed=True)
    physical_cc = (contributor or mode == "live") and command in CC_COMMANDS
    automatic = settings.get("input_control") == "automatic"
    if maintain_on_trial:
        validate_powered_maintain(command, settings, contributor=contributor, mode=mode)
    if contributor and physical_cc:
        validate_contributor_cc_workflow(command, settings, mode)
    measurement = command in MEASUREMENT_COMMANDS
    if contributor and measurement:
        support_policy.validate_measurement_end(command, settings, MAX_SAMPLES)
    if contributor and automatic:
        validate_contributor_automatic_workflow(settings, mode)
    sample_limit = MAX_MEASUREMENT_SAMPLES if measurement and not contributor else MAX_SAMPLES
    if measurement and automatic and mode == "live" and not contributor:
        sample_limit = min(sample_limit, support_policy.PRODUCT_POWERED_MEASUREMENT_MAX_SAMPLES)
    allow_existing_on = settings.get("input_control") == "maintain" and (
        contributor or "csv" not in settings or "maintain" in support_policy.PRODUCT_POWERED_MEASUREMENT_CSV
    )
    contributor_cc = contributor and command in CC_COMMANDS
    quantities = tuple(BASIC_MEASUREMENTS)
    if command == "measure-until":
        quantities = (settings["metric"],)
    if physical_cc and command == "cc-timed-load" and "interval_s" not in settings:
        quantities = ("current",)
    if not physical_cc and command == "cc-timed-load":
        settings.setdefault("interval_s", Decimal(1))
    marker = {"validation_only": True, "validation_scope": hardware_validation} if contributor else {}
    if mode == "dry-run":
        queries = list(QUERIES["input-state"])
        if contributor_cc or (contributor and (automatic or maintain_on_trial)):
            queries += ["FUNC:MODE?", "FUNC?", "CURR:RANG?", "CURR?", "TRAN?", "INP:SHOR:STAT?", "INP:TIM?"]
        if maintain_on_trial:
            queries += ["*IDN?", "INP:STAT?"]
        queries += [BASIC_MEASUREMENTS[item][1] for item in quantities]
        if maintain_on_trial:
            queries += ["INP:STAT?"]
        return {"arguments": {key: str(value) if isinstance(value, Decimal) else value
                              for key, value in settings.items() if key not in {"confirm_input_on", "csv"}},
                **({"measurement": measurement_options(command)} if measurement else {}),
                "csv_requested": "csv" in settings, "hardware_access": False,
                "input_on_requires_confirmation": requires_input_on(command, settings) or maintain_on_trial, **marker,
                **({"queries": queries} if contributor else {}),
                **({"planned_writes": ["SYST:REM", "FUNC:MODE FIX", "FUNC CURR", "CURR:RANG 0.1", "CURR 0.1",
                                       "SYST:REM", "INP ON", "SYST:REM", "INP OFF"],
                    "max_input_on_s": CONTRIBUTOR_MAX_ON_SECONDS} if contributor_cc else {}),
                **({"planned_writes": ["SYST:REM", "INP ON", "SYST:REM", "INP OFF"],
                    "max_input_on_s": CONTRIBUTOR_MAX_ON_SECONDS}
                   if contributor and (automatic or maintain_on_trial) else {}),
                **({"operator_current_trace_required": False,
                    "load_evidence_source": "instrument_current_samples",
                    "sample_interval_s": float(CURRENT_EVIDENCE_INTERVAL_S)}
                   if contributor_cc and command == "cc-timed-load" else {})}

    if simulator is not None and not isinstance(simulator, ControlSimulator):
        raise LoadError("argument_error", "Workflow execution requires a ControlSimulator.")
    retained = deque(maxlen=MAX_RETAINED_MEASUREMENT_SAMPLES) if measurement else []
    result = {"stop_reason": None, "sample_count": 0, "last_measurement": None, **marker}
    if command == "measure-until":
        result["condition_evaluation"] = _condition_summary(settings)

    def finish_samples():
        result["samples"] = list(retained) if measurement else retained
        if measurement:
            result.update(retained_sample_count=len(retained),
                          samples_truncated=result["sample_count"] > len(retained))

    if command in CC_COMMANDS:
        result.update(current_a=float(settings["current"]), range=settings["range"])
    if requires_input_on(command, settings) or maintain_on_trial:
        result.update(input_state="UNKNOWN",
                      cleanup={"required": False, "attempted": False, "off_confirmed": False})
    if automatic:
        result["input_control"] = "automatic"
    if maintain_on_trial:
        result["input_control"] = "maintain"
    if command == "cc-timed-load":
        result["duration_s"] = float(settings["duration_s"])
        if physical_cc:
            result.update(load_duration_confirmed=False, current_samples=[],
                          load_evidence_source="instrument_current_samples")
    if command == "cc-discharge":
        result["capacity_ah"] = 0.0

    execution_started = False
    if execution_evidence is not None:
        execution_evidence["started"] = False

    def run(output_row, check_output=None):
        nonlocal execution_started

        def record_row(row):
            retained.append(row)
            if on_sample is not None:
                on_sample(row)
            if on_progress is not None:
                condition = result.get("condition_evaluation")
                on_progress(row, condition.copy() if condition is not None else None)
            if output_row is not None:
                output_row(row)

        execution_started = True
        if mode == "simulate":
            session = simulator if simulator is not None else ControlSimulator()
            _run(session, command, settings, stop, result, quantities, record_row,
                 execution_evidence=execution_evidence, sample_limit=sample_limit)
            return
        with open_request_session(resource, asrl, open_session, model_id=model_id) as (session, runtime):
            if maintain_on_trial:
                powered_observation(session, command, settings, stop, result, quantities, record_row,
                                    on_write_started=on_write_started, execution_evidence=execution_evidence,
                                    check_output=check_output)
            else:
                _run(session, command, settings, stop, result, quantities, record_row, require_input_off=True,
                     on_write_started=on_write_started, trial=contributor,
                     execution_evidence=execution_evidence, sample_limit=sample_limit,
                     allow_existing_on=allow_existing_on, check_output=check_output)
        result["visa"] = runtime

    started = monotonic()
    csv_created = False
    csv_body_completed = False
    csv_body_error = None
    try:
        _check_stop(stop)
        if "csv" in settings:
            path = Path(settings["csv"])
            fields = ["sample_index", "elapsed_s", *(BASIC_MEASUREMENTS[item][0] for item in quantities)]
            if command == "cc-discharge":
                fields.append("capacity_ah")
            if measurement and mode == "live" and (automatic or allow_existing_on):
                output = PoweredMeasurementCsv(path, fields)
                try:
                    with output:
                        # Return from run after the existing OFF and VISA cleanup.
                        run(output.write, output.check)
                finally:
                    csv_created = output.created.is_set()
                result["csv_written"] = True
            else:
                file = open_csv(path)
                csv_created = True
                with file:
                    try:
                        writer = csv.DictWriter(file, fields)
                        writer.writeheader()
                        file.flush()
                        if command in CC_COMMANDS:
                            # Buffer samples once and export only after load cleanup.
                            failure = None
                            try:
                                run(None)
                            except LoadError as exc:
                                if exc.code == "workflow_cleanup_unconfirmed":
                                    raise
                                failure = exc
                            try:
                                writer.writerows(retained)
                            except (OSError, csv.Error, KeyboardInterrupt) as exc:
                                if failure is None:
                                    raise
                                failure.details["csv_export_error"] = type(exc).__name__
                            if failure is not None:
                                raise failure
                        else:
                            run(writer.writerow)
                    except (LoadError, OSError, csv.Error, KeyboardInterrupt) as exc:
                        csv_body_error = exc
                        raise
                    # An exception leaving a successfully completed body is a close/flush failure.
                    csv_body_completed = True
                result["csv_written"] = True
        else:
            run(None)
    except (LoadError, OSError, csv.Error, KeyboardInterrupt) as exc:
        # Distinguish errors from the CSV body from errors leaving the file context.
        close_failed = csv_body_completed or (csv_body_error is not None and exc is not csv_body_error)
        failure = csv_body_error if close_failed and csv_body_error is not None else exc
        error = failure
        if isinstance(failure, KeyboardInterrupt):
            error = LoadError("interrupted", "Workflow was interrupted.", 3)
        elif isinstance(failure, (OSError, csv.Error)):
            error = LoadError("workflow_csv_failed", "Could not create or write Workflow CSV.", 3,
                              exception_type=type(failure).__name__)
        if close_failed:
            error.details["csv_close_error"] = type(exc).__name__
        if measurement and (error.code == "workflow_csv_failed" or result["stop_reason"] == "condition_met"):
            result["stop_reason"] = None
        cause = error.details.get("original_error") or {}
        reason = {"workflow_timeout": "timeout", "stopping": "stopped", "interrupted": "interrupted"}
        result["stop_reason"] = result["stop_reason"] or reason.get(cause.get("code", error.code), "error")
        finish_samples()
        error.details.update(result, elapsed_s=monotonic() - started)
        if not execution_started and error.code in {"workflow_csv_exists", "workflow_csv_failed"}:
            # The initial UNKNOWN placeholder is not a lost instrument observation.
            error.details["workflow_execution_started"] = False
        if csv_created:
            error.details["csv_incomplete"] = True
        if error is exc:
            raise
        raise error from exc
    finish_samples()
    return {**result, "elapsed_s": monotonic() - started}
