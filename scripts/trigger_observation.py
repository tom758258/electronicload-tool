"""Bounded Trigger capture and sampled-waveform acceptance."""

from decimal import Decimal
from time import monotonic_ns, sleep

from electronicload_tool_core import control as c
from electronicload_tool_core.contributor_control import _trigger_expected_baseline
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID, parse_identity
from electronicload_tool_core.native_control import (
    _check_trigger, _configuration, _finite_list, _list_snapshot, _match, _number,
    _require_trigger_input_on, _snapshot, apply_fixed_cc_selector, fixed_cc_selector_values,
    fixed_cc_selector_writes,
)
from electronicload_tool_core.protection import FAULT_MASK, _condition
from electronicload_tool_core.trigger import (
    TRIGGER_INTERVAL_QUERY, TRIGGER_SOURCE_QUERY, software_trigger, validate_setup,
)
from electronicload_tool_core.visa import (
    VALIDATION_QUERY_BUDGET_S, open_request_session, require_trusted_session, validate_request_connection,
)


TRIGGER_OBSERVATION_COMMAND = "trigger-observe"
# Separate TIMER guard/process allowance within the existing 30 s command and
# 60 s default trial limits. The actual sample window still uses seconds.
TIMER_GUARD_ALLOWANCE_S = 5
# USB LIST observation cadence is independent of VISA's write-to-read delay.
# Eight current slots per default 2 s dwell; reserve a nominal 50 ms RUN tail.
# These are contributor observation budgets, not product VISA pacing or waveform timing.
LIST_OBSERVATION_CYCLE_NS = 250_000_000
LIST_RUN_TAIL_NS = 50_000_000


def execute_trigger_fixed_cc(*, mode, resource, current, range_name, expected, stop,
                             model_id=MODEL_ID, backend="system", asrl=None, on_baseline=None):
    """Temporary zero Fixed CC for the bounded Contributor Trigger trial."""
    if mode not in {"live", "dry-run"} or not isinstance(expected, dict):
        raise LoadError("argument_error", "Supply the Trigger Fixed CC baseline operation.")
    if model_id != MODEL_ID:
        raise LoadError("unsupported_model", "The requested profile is not registered.")
    validate_request_connection(resource, backend, mode=mode, asrl=asrl, allowed=True)
    operation = expected.get("fixed_cc_baseline")
    if operation == "prepare" and set(expected) == {"fixed_cc_baseline"}:
        value, selector = fixed_cc_selector_values(current, 0, range_name)
        if value != 0 or range_name != "low":
            raise LoadError("argument_error", "Trigger preparation requires zero Low-range Fixed CC.")
    elif operation == "restore" and set(expected) == {"fixed_cc_baseline", "selector_a"}:
        value, selector = fixed_cc_selector_values(current, expected["selector_a"], range_name)
    else:
        raise LoadError("argument_error", "Invalid Trigger Fixed CC baseline operation.")
    writes = fixed_cc_selector_writes(value, selector)
    marker = {"validation_only": True, "validation_scope": "trigger"}
    if mode == "dry-run":
        return {**marker, "command": "set-cc", "hardware_access": False,
                "range": range_name, "planned_writes": ["SYST:REM", *writes],
                "conditional_writes": [
                    {"condition": "prepare from Fixed CR with LED ON; verify LED OFF before mode selection",
                     "writes": ["RES:LED:STAT 0"]},
                    {"condition": "prepare from a different supported selection",
                     "writes": ["FUNC:MODE FIX", "FUNC CURR"]},
                ] if operation == "prepare" else [],
                "queries": ["*IDN?", "INP:STAT?", "TRAN?", "INP:SHOR:STAT?",
                            "CURR:SLEW:STAT?", "FUNC:MODE?", "FUNC?", "RES:LED:STAT?",
                            "CURR:RANG?", "CURR?"]}
    with open_request_session(resource, asrl, c.open_session, model_id=model_id) as (session, runtime):
        result = apply_fixed_cc_selector(session, current=value, selector=selector, range_name=range_name,
                                         stop=stop, allow_selection=operation == "prepare", on_snapshot=on_baseline)
        original = result.pop("previous_settings", None)
        return {**marker, "visa": runtime, **result,
                **({"original_fixed_cc": original} if original is not None else {})}


def execute_trigger_observation(*, mode, resource, backend, model_id, expected, seconds,
                                confirmed, deadline_ns=None, asrl=None, on_external_ready=None):
    """Contributor-only sampling of an already authorized, powered Trigger trial."""
    if (model_id != MODEL_ID or mode not in {"live", "dry-run"} or type(seconds) is not int
            or not 1 <= seconds <= 900 or not isinstance(expected, dict)
            or set(expected) not in ({"function", "configuration", "trigger"},
                                     {"function", "configuration", "trigger", "fixed_cc_baseline_a"})
            or not isinstance(expected["trigger"], dict)
            or set(expected["trigger"]) not in ({"source"}, {"source", "interval_s"})):
        raise LoadError("argument_error", "Supply the bounded Contributor Trigger observation settings.")
    trigger = validate_setup(**expected["trigger"])
    source = trigger["source"]
    required_baseline = _trigger_expected_baseline(expected, trigger, expected["function"])
    is_list = source in {"BUS", "EXTERNAL"}
    if source == "MANUAL" or expected["function"] != ("LIST" if is_list else "CC"):
        raise LoadError("unsupported_live_scope", "Observation is limited to the four Contributor Trigger trials.")
    config = _finite_list(expected["configuration"]) if is_list else _configuration(
        "transient-cc", expected["configuration"])
    if is_list:
        if len(config["steps"]) != 2:
            raise LoadError("unsupported_live_scope", "Observation requires the two-step finite LIST trial.")
        a, b = config["steps"]
        levels = {"level_a": a["current_a"], "level_b": b["current_a"],
                  "width_a": a["width_s"], "width_b": b["width_s"], "repeats": config["repeat_count"]}
        needed = (a["width_s"] + b["width_s"]) * config["repeat_count"]
        if min(a["current_a"], b["current_a"]) <= 0:
            raise LoadError("argument_error", "LIST observation requires levels distinguishable from the zero baseline.")
    else:
        if config["transient_mode"] != "pulse":
            raise LoadError("unsupported_live_scope", "Observation requires the Transient CC pulse trial.")
        levels = {"level_a": config["level_a"], "level_b": config["level_b"], "width_a": config["pulse_width"]}
        needed = config["pulse_width"]
        if source == "TIMER":
            levels["interval"] = trigger["interval_s"]
            needed += 2 * trigger["interval_s"]
    if config["range"] != "low" or not all(
        Decimal(0) <= levels[key] <= Decimal(2) for key in ("level_a", "level_b")
    ):
        raise LoadError("unsupported_live_scope", "Observation requires Low range and levels within 2 A.")
    widths = [levels["width_a"]] + ([levels["width_b"]] if is_list else [])
    # Keep the existing conservative query budget and 50 ms sampling wait
    # for admission, independent of the USB session's configured delay.
    minimum_gap = (3 * VALIDATION_QUERY_BUDGET_S if is_list else
                   max(2 * VALIDATION_QUERY_BUDGET_S + 0.05,
                       3 * VALIDATION_QUERY_BUDGET_S if source == "HOLD" else 0))
    if min(0.5, float(min(widths)) / 4) <= minimum_gap:
        raise LoadError("argument_error", "Trigger dwell or pulse is too short for automatic current sampling.")
    if levels["level_a"] == levels["level_b"] or needed > seconds:
        raise LoadError("argument_error", "Trigger observation needs distinct levels and a sufficient window.")
    # The runner gives capture at most one 30 s command, minus its
    # existing 500 ms process-return reserve. Account for unavoidable
    # queries before the event and at completion (not a latency guarantee).
    software = source in {"HOLD", "BUS"}
    guard_queries = 18 if is_list else 17
    fixed_queries = (4 + guard_queries * (2 if software else 1) + int(software)
                     + (2 if is_list else 0) + 4 * int(source == "HOLD"))
    event_seconds = needed - trigger["interval_s"] if source == "TIMER" else needed
    minimum_seconds = float(event_seconds) + fixed_queries * VALIDATION_QUERY_BUDGET_S + 0.3
    if minimum_seconds >= min(seconds, 30) - 0.5:
        raise LoadError("argument_error", "Trigger event and required queries cannot fit the capture deadline.")
    if not confirmed:
        raise LoadError("confirmation_required", "Authorize the bounded Trigger observation.")
    validate_request_connection(resource, backend, mode=mode, asrl=asrl, allowed=True)
    marker = {"validation_only": True, "validation_scope": "trigger"}
    if mode == "dry-run":
        return {**marker, "hardware_access": False,
                "planned_writes": ["SYST:REM", software_trigger(source)] if software else [],
                "queries": ["*IDN?", "FUNC:MODE?", "FUNC?", "INP:STAT?", "TRAN?",
                            "INP:TIM?", "INP:SHOR:STAT?", TRIGGER_SOURCE_QUERY,
                            TRIGGER_INTERVAL_QUERY, "MEAS:CURR?",
                            *(["LIST:RANG?", "LIST:COUN?", "LIST:STEP?", "LIST:LEV? {step}",
                               "LIST:SLEW? {step}", "LIST:WID? {step}", "CURR?", "STAT:QUES:COND?"] if is_list else
                              [*(["CURR?", "MEAS:VOLT?", "VOLT:ON?", "STAT:QUES:COND?"]
                                 if source == "HOLD" else []),
                               "CURR:RANG?", "CURR:TRAN:MODE?", "CURR:TRAN:ALEV?", "CURR:TRAN:BLEV?",
                               "CURR:SLEW:POS?", "CURR:SLEW:NEG?", "CURR:TRAN:AWID?"])],
                "observation_seconds": seconds}
    now = monotonic_ns()
    command_seconds = min(seconds + (TIMER_GUARD_ALLOWANCE_S if source == "TIMER" else 0), 30)
    if (type(deadline_ns) is not int or deadline_ns <= now
            or deadline_ns - now > command_seconds * 10**9):
        raise LoadError("argument_error", "A current, bounded observation deadline is required.")
    # The script owns the existing powered trial and OFF reserve. This command
    # never switches Input ON/OFF or starts a second VISA session.
    samples = []
    phase = "preflight"
    write_attempted = False
    write_confirmed = False
    baseline_class = None
    try:
        with open_request_session(resource, asrl, c.open_session, model_id=model_id) as (session, runtime):
            require_trusted_session(session)
            parse_identity(c._query(session, "*IDN?"))

            def guard():
                if monotonic_ns() >= deadline_ns:
                    raise LoadError("trigger_observation_unconfirmed", "Observation deadline reached.", 3)
                _check_trigger(session, trigger)
                if c._flag(session, "INP:TIM?") != "OFF" or c._flag(session, "INP:SHOR:STAT?") != "OFF":
                    raise LoadError("unsafe_mode", "Trigger observation requires Timer and Short OFF.")
                _require_trigger_input_on(session, None, "Trigger observation")
                if is_list:
                    if c._flag(session, "TRAN?") != "OFF":
                        raise LoadError("unsafe_mode", "LIST observation requires Transient OFF.")
                    _list_snapshot(session, config)
                else:
                    observed = _snapshot(session, "transient-cc", require_hold=False)
                    _match(observed, config)
                    if not observed["enabled"] or observed["input_state"] != "ON":
                        raise LoadError("unsafe_mode", "Transient pulse must be enabled with Input ON.")

            guard()
            if software:
                c._write(session, "SYST:REM")
                guard()
            started = monotonic_ns()
            if source == "TIMER":
                # Guard/startup time is not evidence of a complete pulse.
                # Keep the caller hard deadline and cap the actual sample window.
                deadline_ns = min(deadline_ns, started + seconds * 10**9)

            def list_condition():
                # IT8800 Programming Guide V2.1 p.15, RUN bit 7 of the
                # real-time Questionable condition register (read-only, p.29).
                # Reuse the existing Protection register parser; never read
                # or clear the latched event register.
                before = monotonic_ns()
                condition = _condition(session)
                completed = monotonic_ns()
                if completed >= deadline_ns:
                    raise LoadError("trigger_observation_unconfirmed", "LIST status arrived after the deadline.", 3)
                if condition["raw"] & FAULT_MASK:
                    raise LoadError("trigger_observation_unconfirmed", "LIST observation encountered a protection fault.", 3)
                return {"list_running": "RUN" in condition["flags"],
                        "list_status_started_s": (before - started) / 1e9,
                        "list_status_completed_s": (completed - started) / 1e9}

            def sample():
                before = monotonic_ns()
                current = _number(session, "MEAS:CURR?")
                after = monotonic_ns()
                if abs(current) > Decimal(str(c.RANGE_LIMITS["high"])):
                    raise LoadError("invalid_response", "Trigger current sample exceeds model bounds.", 3)
                if after >= deadline_ns:
                    raise LoadError("trigger_observation_unconfirmed", "Current sample arrived after the deadline.", 3)
                samples.append({"started_s": (before - started) / 1e9, "completed_s": (after - started) / 1e9,
                                "current_a": float(current)})
                return current

            if is_list:
                initial_list = list_condition()
                if initial_list["list_running"]:
                    raise LoadError("trigger_observation_unconfirmed", "LIST was already running before the trial.", 3)
            phase = "baseline"
            fixed_baseline = None
            if source == "HOLD":
                fixed_baseline = c._decimal_readback(session, "CURR?")
                if not Decimal(0) <= fixed_baseline <= Decimal(2):
                    raise LoadError("unsafe_mode", "HOLD fixed CC baseline exceeds the observation ceiling.")
                baseline_class = ("zero" if fixed_baseline == 0 else
                                  "level_a" if fixed_baseline == levels["level_a"] else
                                  "level_b" if fixed_baseline == levels["level_b"] else "other")
                if (fixed_baseline in (levels["level_a"], levels["level_b"])
                        or (required_baseline is not None and fixed_baseline != required_baseline)):
                    raise LoadError("trigger_observation_unconfirmed",
                                    "HOLD Fixed CC baseline is not distinguishable or authorized.", 3)
                loaded_voltage = _number(session, "MEAS:VOLT?")
                von_threshold = _number(session, "VOLT:ON?")
                condition = _condition(session)
                if loaded_voltage <= von_threshold or condition["raw"] & FAULT_MASK:
                    raise LoadError("trigger_observation_unconfirmed",
                                    "HOLD input voltage or protection condition blocks observation.", 3)
            baseline = sample()
            if is_list:
                samples[-1].update(initial_list)
            if source != "TIMER":
                wanted = Decimal(0) if is_list else fixed_baseline
                tolerance = min(Decimal("0.01"), abs(levels["level_a"] - levels["level_b"]) / 4)
                if is_list:
                    tolerance = min(tolerance, levels["level_a"] / 4, levels["level_b"] / 4)
                if abs(baseline - wanted) > tolerance:
                    raise LoadError("trigger_observation_unconfirmed", "Pre-trigger current baseline was not observed.", 3)
            if software:
                phase = "dispatch"
                _require_trigger_input_on(session, None, "Trigger observation")
                # Actual process startup and readback latency can consume more
                # than the preview's minimum. Do not dispatch an event that can
                # no longer finish within the already authorized capture window.
                event_reserve_ns = int((float(event_seconds) + (3 if is_list else 2) * VALIDATION_QUERY_BUDGET_S + 0.3) * 1e9)
                if deadline_ns - monotonic_ns() <= event_reserve_ns:
                    raise LoadError("trigger_observation_unconfirmed", "No time remains for the complete software Trigger observation.", 3)
                write_attempted = True
                c._write(session, software_trigger(source))
                write_confirmed = True
            elif source == "EXTERNAL" and on_external_ready is not None:
                on_external_ready()
            # Leave time for the final state query and process return. An overrun or
            # lost exchange is still handled by the existing script deadline.
            phase = "waveform"
            reserve_ns = 300_000_000 + (int(VALIDATION_QUERY_BUDGET_S * 10**9) if is_list else 0)
            saw_list_running = False
            paced_list = is_list
            if paced_list:
                # Fit whole slots into the configured finite LIST duration so
                # non-default widths do not shift the RUN completion phase.
                duration_ns = int(event_seconds * 10**9)
                slots = (duration_ns + LIST_OBSERVATION_CYCLE_NS - 1) // LIST_OBSERVATION_CYCLE_NS
                cycle_ns = duration_ns // slots
                cycle_start_ns = monotonic_ns()

            def wait_list_slot(target_ns):
                now_ns = monotonic_ns()
                if max(now_ns, target_ns) + reserve_ns >= deadline_ns:
                    return False
                if target_ns > now_ns:
                    sleep((target_ns - now_ns) / 1e9)
                return monotonic_ns() + reserve_ns < deadline_ns

            while monotonic_ns() + reserve_ns < deadline_ns and len(samples) < 10000:
                if paced_list and monotonic_ns() >= cycle_start_ns + cycle_ns:
                    # A missed entire slot re-anchors the schedule, never
                    # replaying expired queries in a catch-up burst.
                    cycle_start_ns = monotonic_ns()
                sample()
                list_ended = False
                if is_list:
                    if paced_list:
                        # Reserve the elapsed current-query cost for RUN as well.
                        # Slow exchanges use the remaining slot without extra wait.
                        elapsed_ns = monotonic_ns() - cycle_start_ns
                        run_due_ns = cycle_start_ns + min(
                            cycle_ns - LIST_RUN_TAIL_NS, cycle_ns - elapsed_ns)
                        if not wait_list_slot(run_due_ns):
                            break
                    state = list_condition()
                    samples[-1].update(state)
                    list_ended = saw_list_running and not state["list_running"]
                    saw_list_running |= state["list_running"]
                evidence = sampled_waveform_evidence(samples, source=source,
                                                     baseline_current=fixed_baseline, **levels)
                if evidence is not None:
                    if baseline_class is not None:
                        evidence["fixed_baseline_class"] = baseline_class
                    _require_trigger_input_on(session, None, "Trigger observation")
                    if monotonic_ns() >= deadline_ns:
                        break
                    return {**marker, "visa": runtime, "input_state": "ON", "trigger_source": source,
                            "waveform_completion_known": True, "observation": evidence, "samples": samples}
                if list_ended:
                    # The first observed completion is final evidence. Do not
                    # wait for another cycle to replace a failed waveform.
                    break
                if paced_list:
                    # Preserve the scheduled phase after ordinary sleep
                    # overshoot; only a query overrun re-anchors the next slot.
                    cycle_start_ns = max(cycle_start_ns + cycle_ns, monotonic_ns())
                    if not wait_list_slot(cycle_start_ns):
                        break
                elif not is_list:
                    sleep(min(0.05, max(0, (deadline_ns - monotonic_ns()) / 1e9)))
            raise LoadError("trigger_observation_unconfirmed", "Current samples did not establish the expected waveform.",
                            3, sample_count=len(samples), trigger_source=source)
    except LoadError as exc:
        exc.details.update(trigger_source=source, observation_phase=phase,
                           software_trigger_write_attempted=write_attempted,
                           software_trigger_write_confirmed=write_confirmed,
                           sample_count=len(samples), samples=samples)
        if baseline_class is not None:
            exc.details["fixed_baseline_class"] = baseline_class
        raise


def sampled_waveform_evidence(samples, *, source, level_a, level_b, width_a,
                              width_b=None, repeats=1, interval=None, baseline_current=None):
    """Recognize time-bracketed sampled plateaus, not continuous calibration."""
    if len(samples) < 3:
        return None
    widths = [float(width_a)] + ([float(width_b)] if width_b is not None else [])
    gap_limit = min(0.5, min(widths) / 4)
    gap = max(max(item["completed_s"] - item["started_s"] for item in samples),
              max(right["completed_s"] - left["started_s"]
                  for left, right in zip(samples, samples[1:])))
    if gap <= 0 or gap > gap_limit:
        return None
    is_list = width_b is not None
    # HOLD starts at the configured Fixed CC level until its first software
    # Trigger. Keep the historical B baseline for TIMER and older callers.
    observed_hold_origin = source == "HOLD" and baseline_current is not None
    levels = ({"S": Decimal(str(baseline_current)), "A": level_a, "B": level_b}
              if observed_hold_origin else {"A": level_a, "B": level_b})
    if is_list:
        levels["Z"] = Decimal(0)
    distances = [abs(left - right) for index, left in enumerate(levels.values())
                 for right in list(levels.values())[index + 1:]]
    tolerance = min(Decimal("0.01"), min(distances) / 4)
    if tolerance <= 0:
        return None
    terminal = None
    if is_list:
        # A final current level may remain after LIST completion. Only
        # the observed RUN transition establishes the final dwell boundary.
        states = [item.get("list_running") for item in samples]
        if states[0] is not False or states[-1] is not False or True not in states:
            return None
        first_running = states.index(True)
        if any(state is not False for state in states[:first_running]) or not all(
            state is True for state in states[first_running:-1]
        ):
            return None
        terminal = samples[-1].get("list_status_completed_s")
        terminal_start = samples[-1].get("list_status_started_s")
        last_running = samples[-2].get("list_status_started_s")
        last_running_end = samples[-2].get("list_status_completed_s")
        if (None in (terminal, terminal_start, last_running, last_running_end)
                or not samples[-2]["completed_s"] <= last_running <= last_running_end
                <= samples[-1]["started_s"] <= samples[-1]["completed_s"] <= terminal_start <= terminal
                or terminal - last_running > gap_limit):
            return None
        # The final current sample may already be the terminal level;
        # do not count it as a verified running plateau.
        waveform_samples = samples[:-1]
    else:
        waveform_samples = samples
    runs = []
    for sample in waveform_samples:
        value = Decimal(str(sample["current_a"]))
        label = next((key for key, wanted in levels.items() if abs(value - wanted) <= tolerance), None)
        if label is None:
            # Keep unknown samples as separate runs rather than joining
            # disjoint plateaus across an unobserved or out-of-band interval.
            label = "?"
        if runs and runs[-1][0] == label:
            runs[-1][1].append(sample)
        else:
            runs.append((label, [sample]))

    # Only bounded, in-range transitions between different known plateaus
    # may be skipped for Transient pulses and finite LIST steps. Retain their
    # measured duration in the boundary uncertainty; never merge disjoint
    # same-level plateaus.
    transition_spans = {}
    bounded_edges = is_list or observed_hold_origin or source == "TIMER"
    if bounded_edges:
        stable = []
        allowed = {("S", "A"), ("A", "B")} if observed_hold_origin else {("B", "A"), ("A", "B")}
        if is_list:
            allowed = {("Z", "A"), ("A", "B"), ("B", "A")}
        for index, (label, values) in enumerate(runs):
            if label == "?" and 0 < index < len(runs) - 1:
                left, right = runs[index - 1][0], runs[index + 1][0]
                if (left, right) in allowed:
                    lo, hi = sorted((levels[left], levels[right]))
                    span = values[-1]["completed_s"] - values[0]["started_s"]
                    if (0 <= span <= gap_limit and all(
                            lo <= Decimal(str(item["current_a"])) <= hi for item in values)):
                        transition_spans[len(stable)] = span
                        continue
            stable.append((label, values))
        runs = stable

    plateau_brackets = []

    def plateau(index, duration, *, terminal_s=None, run_lag=0):
        values = runs[index][1]
        if len(values) < 2:
            return False
        first, last = values[0], values[-1]
        before = runs[index - 1][1][-1]
        if first["completed_s"] - before["started_s"] > 2 * gap + transition_spans.get(index, 0):
            return False
        lower = last["started_s"] - first["completed_s"]
        if not bounded_edges and lower + 2 * gap < duration:
            return False
        if index + 1 == len(runs):
            if terminal_s is None:
                return False
            after_completed = terminal_s
        else:
            after_completed = runs[index + 1][1][0]["completed_s"]
        if after_completed - last["started_s"] > 2 * gap + transition_spans.get(index + 1, 0):
            return False
        upper = after_completed - before["started_s"]
        if bounded_edges:
            # Use the observed local edge bounds, not an extra global margin.
            # RUN bounds the end of the final dwell; the terminal current is
            # still excluded from the running plateau evidence.
            end_lower = last_running if terminal_s is not None else last["started_s"]
            entry_lower = max(before["started_s"],
                              first["completed_s"] - gap - transition_spans.get(index, 0))
            exit_upper = min(after_completed, end_lower + gap + transition_spans.get(index + 1, 0))
            if terminal_s is not None and run_lag:
                # RUN and current are separate exchanges. In the narrowly
                # bounded delayed-RUN case below, a final current sample can
                # precede the observed RUN clear but follow physical completion.
                # Require two confirmed B samples before the inferred end.
                end_lower = max(end_lower - run_lag, values[1]["completed_s"])
            lower = end_lower - first["completed_s"]
            upper = exit_upper - entry_lower
            plateau_brackets.append((entry_lower, first["completed_s"], end_lower, exit_upper))
        return lower <= duration <= upper

    labels = [run[0] for run in runs]
    if is_list:
        pattern = ["Z", *(["A", "B"] * repeats)]
        if labels != pattern:
            return None
        # Retain the normal RUN contract. At fast query cadence the first
        # A current may be visible one exchange before RUN is reported. Admit
        # only that single adjacent edge, with two subsequent RUN-confirmed A
        # samples and a bounded, common offset for the RUN start/end timeline.
        # A late RUN during B or a long unconfirmed A dwell still fails.
        unconfirmed = [item for _, values in runs[1:] for item in values
                       if item.get("list_running") is not True]
        run_lag = 0
        if unconfirmed:
            first_a = runs[1][1]
            if (len(unconfirmed) != 1 or len(first_a) < 3 or unconfirmed[0] is not first_a[0]
                    or samples[first_running] is not first_a[1]
                    or samples[first_running - 1] is not first_a[0]):
                return None
            prior, following = first_a[:2]
            run_start_lower = prior.get("list_status_started_s")
            prior_end = prior.get("list_status_completed_s")
            next_start = following.get("list_status_started_s")
            run_start_upper = following.get("list_status_completed_s")
            if (None in (run_start_lower, prior_end, next_start, run_start_upper)
                    or not prior["completed_s"] <= run_start_lower <= prior_end
                    <= following["started_s"] <= following["completed_s"]
                    <= next_start <= run_start_upper
                    or run_start_upper - run_start_lower > gap_limit):
                return None
            run_lag = min(gap, run_start_upper - run_start_lower)
            if run_lag <= 0:
                return None
        if not all(plateau(index, widths[(index - 1) % 2],
                           terminal_s=terminal if index == len(pattern) - 1 else None,
                           run_lag=run_lag if index == len(pattern) - 1 else 0)
                   for index in range(1, len(pattern))):
            return None
        # All dwell boundaries must agree on one finite LIST timeline. A
        # shared transition cannot be spent independently on both steps.
        earliest, latest = float("-inf"), float("inf")
        elapsed = 0.0
        for index, (entry_lower, entry_upper, exit_lower, exit_upper) in enumerate(plateau_brackets):
            earliest = max(earliest, entry_lower - elapsed)
            latest = min(latest, entry_upper - elapsed)
            elapsed += widths[index % 2]
            earliest = max(earliest, exit_lower - elapsed)
            latest = min(latest, exit_upper - elapsed)
        if earliest > latest:
            return None
        if run_lag:
            # The same nonnegative reporting offset must explain BOTH RUN
            # edges relative to the single current timeline. Do not spend a
            # separate extra margin on each dwell or accept a late RUN with
            # the wrong duration. The offset is bounded by the measured
            # adjacent exchanges, never the 0.5 s gap ceiling.
            run_earliest = max(run_start_lower, last_running - elapsed)
            run_latest = min(run_start_upper, terminal - elapsed)
            if (run_earliest > run_latest
                    or max(0, run_earliest - latest) > min(run_lag, run_latest - earliest)):
                return None
        events = repeats
    else:
        pattern = (["B", "A", "B", "A", "B"] if source == "TIMER" else
                   ["S", "A", "B"] if observed_hold_origin else ["B", "A", "B"])
        if observed_hold_origin and (labels != pattern or len(runs[-1][1]) < 2):
            return None
        events = 2 if source == "TIMER" else 1
        found = False
        for start in range(len(labels) - len(pattern) + 1):
            if labels[start:start + len(pattern)] != pattern or (source == "HOLD" and start != 0):
                continue
            plateau_brackets.clear()
            if not all(plateau(index, widths[0]) for index in range(start + 1, start + len(pattern), 2)):
                continue
            if source == "TIMER":
                # Both pulse starts and ends must fit one Width/Interval timeline.
                earliest, latest = float("-inf"), float("inf")
                for i, (entry_lower, entry_upper, exit_lower, exit_upper) in enumerate(plateau_brackets):
                    offset = i * float(interval)
                    earliest = max(earliest, entry_lower - offset, exit_lower - offset - widths[0])
                    latest = min(latest, entry_upper - offset, exit_upper - offset - widths[0])
                if earliest > latest:
                    continue
            found = True
            break
        if not found:
            return None
    return {"source": "instrument_current_samples", "sample_count": len(samples),
            "max_sample_gap_s": gap, "events_confirmed": events,
            **({"list_run_completed": True,
                "list_run_bracket": {"last_running_started_s": last_running,
                                     "first_stopped_completed_s": terminal,
                                     "uncertainty_s": terminal - last_running}}
               if is_list else {}),
            **({"list_run_start_bracket": {"last_idle_started_s": run_start_lower,
                                          "first_running_completed_s": run_start_upper,
                                          "max_reporting_offset_s": run_lag}}
               if is_list and run_lag else {})}
