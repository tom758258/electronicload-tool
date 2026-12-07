"""Trigger Source behavior, physical command routing with recording fakes and CLI JSON."""

import json
from contextlib import contextmanager
from decimal import Decimal
from threading import Event

import pytest

from electronicload_tool_cli import cli
from electronicload_tool_core import control, visa
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.simulator import ControlSimulator
from scripts import contributor_settings, trigger_observation, validation_cli
from scripts.trigger_observation import sampled_waveform_evidence
from test_control_core import RESOURCE, session
from test_hardware_validation import ValidationFake, transient
from test_list_core import configuration as list_configuration


class TriggerFake(ValidationFake):
    def __init__(self):
        super().__init__()
        self.values.update({"TRIG:SOUR": "EXT", "TRIG:TIM": "0.375", "INP:TIM": "0",
                            "LIST:RANG": "6", "LIST:COUN": "1", "LIST:STEP": "2", "STAT:QUES:COND": "0"})
        self.list_steps = {}

    def write(self, command):
        super().write(command)
        key, _, value = command.partition(" ")
        if self.remote and command != self.ignore:
            if command == "FUNC:MODE LIST":
                self.mode = "LIST"
                self.range = float(self.values["LIST:RANG"])
            if key == "LIST:WID" and self.mode == "LIST":
                return
            if key in {"LIST:LEV", "LIST:SLEW", "LIST:WID"}:
                index, token = value.split(",")
                self.list_steps[f"{key}? {index}"] = token

    def query(self, command):
        if command in self.list_steps:
            self.calls.append(command)
            return self.list_steps[command]
        return super().query(command)


def physical(command, **arguments):
    return control.execute(command, resource=RESOURCE, hardware_validation="trigger", **arguments)


@pytest.mark.parametrize("scenario", [
    "recall_works", "recall_ignored", "unrestorable", "stale_slot", "unknown_slot", "lost_after_recall",
    "second_save_ignored", "unknown_stale_slot", "transient_enabled", "fixed_cv", "selected_list", "long_buffer", "medium_buffer",
])
def test_contributor_list_requires_independent_recall_then_restores_working_buffer(
    monkeypatch, capsys, scenario,
):
    class SettingsList(TriggerFake):
        def __init__(self):
            super().__init__()
            self.list_steps = {f"LIST:{key}? {index}": value for index in (1, 2)
                               for key, value in (("LEV", ".2"), ("SLEW", ".1"), ("WID", "0.3"))}
            self.slots = {1: {**self.list_steps, "LIST:WID? 1": "1"}}
            self.save_count = 0

        def write(self, command):
            super().write(command)
            if command == "LIST:SAV 1" and self.mode == "LIST":
                self.save_count += 1
                if (scenario not in {"stale_slot", "unknown_stale_slot"}
                        and not (scenario == "second_save_ignored" and self.save_count == 2)):
                    self.slots[1] = self.list_steps.copy()
            if command == "LIST:RCL 1" and self.mode == "FIX":
                if scenario not in {"recall_ignored", "lost_after_recall"}:
                    self.list_steps = self.slots[1].copy()
                if scenario == "lost_after_recall":
                    self.response_errors["FUNC:MODE?"] = TimeoutError()

    fake = SettingsList()
    if scenario in {"long_buffer", "medium_buffer"}:
        count = 84 if scenario == "long_buffer" else 25
        fake.values["LIST:STEP"] = str(count)
        fake.list_steps = {f"LIST:{key}? {index}": value for index in range(1, count + 1)
                           for key, value in (("LEV", ".2"), ("SLEW", ".1"), ("WID", "0.3"))}
    fake.range = 0
    fake.transient = scenario == "transient_enabled"
    if scenario == "fixed_cv":
        fake.function = "VOLT"
    if scenario == "selected_list":
        fake.mode = "LIST"
    if scenario == "unrestorable":
        fake.values["LIST:RANG"] = "0.1"  # Readable number without a restorable LIST range mapping.
    start = fake.list_steps.copy()
    now = 1_000_000_000
    query = fake.query

    def timed_query(command):
        nonlocal now
        now += 150_000_000
        return query(command)

    monkeypatch.setattr(fake, "query", timed_query)
    monkeypatch.setattr(contributor_settings, "monotonic_ns", lambda: now)
    session(fake, monkeypatch)
    args = ["contributor-settings", "--trial", "list-cc", "--slot", "1", "--resource", RESOURCE, "--json"]
    if scenario not in {"unknown_slot", "unknown_stale_slot"}:
        args += ["--previous-slot-width", "1"]
    assert validation_cli.main(args) == 2 and not fake.calls
    capsys.readouterr()
    status = validation_cli.main([*args, "--confirm-isolated"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    if scenario in {"transient_enabled", "fixed_cv", "selected_list"}:
        assert status != 0 and result["error"]["details"]["no_settings_written"]
        assert fake.save_count == 0
        assert fake.transient == (scenario == "transient_enabled")
        assert fake.mode == ("LIST" if scenario == "selected_list" else "FIX")
        if scenario == "fixed_cv":
            assert fake.function == "VOLT"
        assert all("?" in command for command in fake.calls)
        return
    if scenario == "long_buffer":
        assert status == 3 and result["error"]["code"] == "settings_budget_insufficient"
        assert result["error"]["details"]["no_settings_written"]
        assert fake.list_steps == start and fake.save_count == 0 and all("?" in command for command in fake.calls)
        return
    if scenario == "unrestorable":
        assert status == 3 and result["error"]["code"] == "list_baseline_unrestorable"
        assert result["error"]["details"]["no_settings_written"]
        assert all("?" in command for command in fake.calls)
        assert not output.err
        return

    snapshot = json.loads(output.err.removeprefix("Settings recovery baseline (private): "))
    assert snapshot["working_list"]["steps"][0]["width_s"] == "0.3"
    assert snapshot["fixed_cc"]["range"] == "low"
    if scenario == "lost_after_recall":
        assert status == 3 and result["error"]["details"]["manual_action_required"]
        assert fake.mode == "FIX" and fake.list_steps["LIST:WID? 1"] == "2"
        assert fake.calls[-2:] == ["LIST:RCL 1", "FUNC:MODE?"]
        return

    if scenario in {"recall_works", "unknown_slot", "medium_buffer"}:
        assert status == 0
        details = result["result"]
        assert details["recall_confirmed"] and details["restored"]
        assert details["save_confirmed"] is True and details["saved_slot"] == 1
        assert fake.save_count == 2
        assert fake.slots[1]["LIST:WID? 1"] == details["a_width_s"]
        assert details["a_width_s"] != details["b_width_s"]
    else:
        assert status == 3
        assert result["error"]["code"] == "readback_mismatch" and result["error"]["details"]["restored"]
        details = result["error"]["details"]
        assert details["list_phase"] in {"Baseline Recall", "Final Recall"}
        assert details["query"] == "LIST:WID? 1" and details["step"] == 1
        assert Decimal(details["expected"]) in (1, 2, 3)
        assert "observed" not in details or Decimal(details["observed"]) != Decimal(details["expected"])
    assert fake.list_steps == start and fake.mode == "FIX" and not fake.input
    assert fake.range == 0
    assert now < 301_000_000_000
    writes = [command for command in fake.calls if "?" not in command]
    assert "INP ON" not in writes
    if scenario in {"recall_works", "unknown_slot", "medium_buffer"}:
        assert writes.count("LIST:SAV 1") == writes.count("LIST:RCL 1") == 2



@pytest.mark.parametrize("trial,deadline_s", [("list", 30), ("list-cc", 300)])
def test_empty_working_list_is_initialized_and_retained_after_authorized_trial(
    monkeypatch, capsys, trial, deadline_s,
):
    class EmptyList(TriggerFake):
        def __init__(self):
            super().__init__()
            self.range = 0
            self.values.update({"LIST:RANG": "0", "LIST:COUN": "0", "LIST:STEP": "0"})
            self.slots = {}

        def write(self, command):
            super().write(command)
            if command == "LIST:SAV 1" and self.mode == "LIST":
                self.slots[1] = self.list_steps.copy()
            elif command == "LIST:RCL 1" and self.mode == "FIX":
                self.list_steps = self.slots[1].copy()

    fake = EmptyList()
    now = 1_000_000_000
    query = fake.query

    def query_with_delay(command):
        nonlocal now
        result = query(command)
        now += 150_000_000
        return result

    monkeypatch.setattr(fake, "query", query_with_delay)
    monkeypatch.setattr(contributor_settings, "monotonic_ns", lambda: now)
    session(fake, monkeypatch)
    args = ["contributor-settings", "--trial", trial, "--resource", RESOURCE, "--json",
            "--deadline-ns", str(now + deadline_s * 10**9)]
    if trial == "list":
        args.append("--readback-trial")
    else:
        args.extend(["--slot", "1"])
    assert validation_cli.main(args) == 2 and not fake.calls
    capsys.readouterr()
    status = validation_cli.main([*args, "--confirm-isolated"])
    payload = json.loads(capsys.readouterr().out)
    assert status == 0, payload
    result = payload["result"]
    assert result["restored"] and result["input_state"] == "OFF"
    assert result["baseline_initialized"] is True
    assert result["original_settings_restored"] is False
    assert fake.values["LIST:STEP"] == "2"
    assert fake.values["LIST:COUN"] == "1"
    assert fake.values["LIST:RANG"] == "6"
    assert fake.list_steps["LIST:LEV? 1"] == "0.1"
    assert fake.list_steps["LIST:LEV? 2"] == "0.2"
    assert fake.list_steps["LIST:WID? 1"] == "1"
    assert fake.list_steps["LIST:WID? 2"] == "1"
    assert fake.mode == "FIX" and not fake.input
    assert fake.range == 0
    assert not any(command == "INP ON" for command in fake.calls)
    if trial == "list-cc":
        assert result["save_confirmed"] and result["recall_confirmed"]
        assert "LIST:SAV 1" in fake.calls and "LIST:RCL 1" in fake.calls
    else:
        assert not any(command.startswith(("LIST:SAV", "LIST:RCL")) for command in fake.calls)


def test_blank_list_partial_header_is_rejected_before_any_write(monkeypatch, capsys):
    fake = TriggerFake()
    fake.values.update({"LIST:RANG": "0", "LIST:STEP": "0", "LIST:COUN": "1"})
    session(fake, monkeypatch)
    status = validation_cli.main([
        "contributor-settings", "--trial", "list", "--readback-trial",
        "--resource", RESOURCE, "--json", "--confirm-isolated",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert status == 3
    assert payload["error"]["code"] == "list_baseline_unrestorable"
    assert payload["error"]["details"]["no_settings_written"]
    assert all("?" in command for command in fake.calls)

def test_blank_list_uncertain_initialization_write_never_blindly_restores(monkeypatch, capsys):
    fake = TriggerFake()
    fake.values.update({"LIST:RANG": "0", "LIST:STEP": "0", "LIST:COUN": "0"})
    fake.write_fail = "LIST:STEP 2"
    session(fake, monkeypatch)
    status = validation_cli.main([
        "contributor-settings", "--trial", "list", "--readback-trial",
        "--resource", RESOURCE, "--json", "--confirm-isolated",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert status == 3
    assert payload["error"]["code"] == "settings_restore_unconfirmed"
    assert payload["error"]["details"]["manual_action_required"]
    assert fake.calls.count("LIST:STEP 2") == 1
    assert "INP ON" not in fake.calls
    assert not any(command.startswith("LIST:WID ") for command in fake.calls)


@pytest.mark.parametrize("ignored_width,count,origin,remaining_s,delay_case", [
    (False, 2, "CURR", 30, None), (True, 2, "CURR", 30, None),
    (False, 2, "VOLT", 30, None), (False, 2, "RES", 30, None), (False, 2, "POW", 30, None),
    (False, 25, "CURR", 30, None), (False, 84, "CURR", 30, None), (False, 2, "CURR", 6, None),
    (False, 2, "CURR", 30, "slow_baseline"), (False, 2, "CURR", 30, "after_write"),
])
def test_readback_list_buffer_without_slot_or_trigger(
    monkeypatch, capsys, ignored_width, count, origin, remaining_s, delay_case,
):
    fake = TriggerFake()
    fake.range = 0
    fake.function = origin
    fake.values["LIST:STEP"] = str(count)
    fake.list_steps = {f"LIST:{key}? {index}": value for index in range(1, count + 1)
                       for key, value in (("LEV", ".2"), ("SLEW", "0.1234567890123456789"),
                                          ("WID", "0.3000000000000000001"))}
    original = fake.list_steps.copy()
    now = 1_000_000_000
    query = fake.query

    def timed_query(command):
        nonlocal now
        response = query(command)
        now += 500_000_000 if delay_case == "slow_baseline" and command.startswith("LIST:") else 150_000_000
        return response

    write = fake.write

    def timed_write(command):
        nonlocal now
        write(command)
        if delay_case == "after_write" and command == "LIST:WID 1,1":
            now = 26_000_000_000

    monkeypatch.setattr(fake, "query", timed_query)
    monkeypatch.setattr(fake, "write", timed_write)
    monkeypatch.setattr(contributor_settings, "monotonic_ns", lambda: now)
    if ignored_width:
        fake.ignore = "LIST:WID 1,1"
    session(fake, monkeypatch)
    args = ["contributor-settings", "--trial", "list", "--resource", RESOURCE, "--json", "--confirm-isolated",
            "--deadline-ns", str(now + remaining_s * 10**9)]
    status = validation_cli.main(args)
    outcome = json.loads(capsys.readouterr().out)
    if count > 2 or remaining_s < 30 or delay_case == "slow_baseline":
        assert status == 3 and outcome["error"]["code"] == "settings_budget_insufficient"
        assert outcome["error"]["details"]["no_settings_written"]
        assert all("?" in command for command in fake.calls)
        assert fake.list_steps == original and fake.mode == "FIX" and fake.function == origin and not fake.input
        return
    assert now < 31_000_000_000
    if delay_case == "after_write":
        assert status == 3 and outcome["error"]["code"] == "settings_budget_insufficient"
        assert outcome["error"]["details"]["restored"]
        assert fake.list_steps == original and fake.mode == "FIX" and not fake.input
        assert "FUNC:MODE LIST" not in fake.calls
        return
    if ignored_width:
        assert status == 3 and outcome["error"]["code"] == "readback_mismatch"
        details = outcome["error"]["details"]
        assert details == {"list_phase": "Automatic readback", "query": "LIST:WID? 1",
                           "step": 1, "expected": "1", "restored": True, "input_state": "OFF"}
    else:
        assert status == 0
        result = outcome["result"]
        assert result["observed"]["selected"] and result["restored"]
        steps = result["observed"]["configuration"]["steps"]
        assert steps[0]["width_s"] == "1"
        assert steps[1]["width_s"] == original["LIST:WID? 2"]
        assert steps[0]["slew_a_per_us"] == original["LIST:SLEW? 1"]
    assert fake.list_steps == original and fake.mode == "FIX" and fake.function == origin and not fake.input
    assert fake.range == 0
    assert not any(call.startswith(("LIST:SAV", "LIST:RCL", "INP ON", "TRIG")) and "?" not in call
                   for call in fake.calls)



@pytest.mark.parametrize("source,scenario", [
    ("HOLD", "expected"), ("HOLD", "missing"), ("HOLD", "short"),
    ("TIMER", "expected"), ("TIMER", "wrong_interval"), ("TIMER", "bad_transition"),
    ("BUS", "expected"), ("BUS", "wrong_order"), ("EXTERNAL", "expected"),
    ("BUS", "stuck"), ("EXTERNAL", "stuck"), ("BUS", "extra_cycle"), ("BUS", "early_end"),
    ("BUS", "terminal_last"),
    ("HOLD", "sparse"),
])
def test_sampled_trigger_evidence_requires_levels_and_time_brackets(source, scenario):
    is_list = source in {"BUS", "EXTERNAL"}
    step = 1.0 if scenario == "sparse" else 0.2
    samples = []
    for index in range(int(14 / step) + 1):
        t = index * step
        current = 0.0 if is_list else 0.2
        if is_list:
            if 1 <= t < 3:
                current = 0.2 if scenario == "wrong_order" else 0.1
            elif 3 <= t < 5:
                current = 0.1 if scenario == "wrong_order" else 0.2
        elif scenario != "missing":
            starts = [1] if source == "HOLD" else [1, 8 if scenario == "wrong_interval" else 6]
            if any(start <= t < start + (0.4 if scenario == "short" else 2) for start in starts):
                current = 0.1
            if source == "TIMER" and any(abs(t - (start + 2)) < 1e-9 for start in starts):
                current = 0.35 if scenario == "bad_transition" else 0.15
        sample = {"started_s": t, "completed_s": t + 0.02, "current_a": current}
        if is_list:
            end = 4 if scenario == "early_end" else 9 if scenario == "extra_cycle" else 5
            running = t >= 1 and (t < end or scenario == "stuck")
            if scenario == "extra_cycle" and 5 <= t < 9:
                sample["current_a"] = 0.1 if t < 7 else 0.2
            if scenario in {"stuck", "terminal_last"} and t >= 5:
                sample["current_a"] = 0.2
            sample.update(list_running=running, list_status_started_s=t + 0.02,
                          list_status_completed_s=t + 0.04)
        samples.append(sample)
        if is_list and t >= 1 and not running:
            break
    evidence = sampled_waveform_evidence(
        samples, source=source, level_a=control._decimal("0.1"), level_b=control._decimal("0.2"),
        width_a=2, width_b=2 if is_list else None, interval=5 if source == "TIMER" else None,
    )
    assert (evidence is not None) == (scenario in {"expected", "terminal_last"})
    if evidence:
        assert evidence["events_confirmed"] == (2 if source == "TIMER" else 1)
        if is_list:
            assert evidence["list_run_completed"] is True


@pytest.mark.parametrize("source,scenario", [
    ("BUS", "repeat"), ("EXTERNAL", "repeat"), ("BUS", "bad_transition"),
    ("EXTERNAL", "long_transition"), ("BUS", "early_end"),
    ("EXTERNAL", "incompatible_widths"), ("BUS", "run_gap"),
    ("EXTERNAL", "width_gap"), ("BUS", "sparse"),
    ("BUS", "expected"), ("BUS", "late_run"), ("EXTERNAL", "late_run"),
    ("BUS", "terminal_only_run"), ("EXTERNAL", "terminal_only_run"),
])
def test_sampled_list_trigger_with_query_latency(source, scenario):
    # Synthetic 150 ms current and RUN queries; the terminal current is not
    # evidence of another running plateau. No physical run data is used.
    currents = [0, 0, 0.06, *([0.1] * 5), 0.15, *([0.2] * 5), 0.2]
    repeats = 1
    width_a = width_b = 2
    if scenario == "repeat":
        currents = [0, 0, 0.06, *([0.1] * 5), 0.15, *([0.2] * 6),
                    0.15, *([0.1] * 6), 0.15, *([0.2] * 5), 0.2]
        repeats = 2
    elif scenario == "bad_transition":
        currents[8] = 0.35
    elif scenario == "long_transition":
        currents[7:10] = [0.15] * 3
    elif scenario == "early_end":
        del currents[-4:-2]
    elif scenario == "incompatible_widths":
        # Each dwell can fit separately, but not the same LIST timeline.
        width_b = 2.1
    elif scenario == "width_gap":
        width_a = 1.7  # Width / 4 is stricter than 0.5 s.
    samples = []
    for index, current in enumerate(currents):
        t = index * 0.3 + 0.15
        sample = {"started_s": t, "completed_s": t + 0.15, "current_a": current,
                  "list_running": 0 < index < len(currents) - 1,
                  "list_status_started_s": t + 0.15, "list_status_completed_s": t + 0.3}
        if index == 0:
            sample.update(list_status_started_s=0, list_status_completed_s=0.15)
        samples.append(sample)
    if scenario == "run_gap":
        samples[-1]["list_status_completed_s"] += 0.1
    elif scenario == "sparse":
        del samples[5]
    elif scenario in {"late_run", "terminal_only_run"}:
        # A complete-looking current waveform is not a running LIST if RUN
        # starts only during B or at the final nonterminal sample.
        first_running = 9 if scenario == "late_run" else len(samples) - 2
        for index, sample in enumerate(samples):
            sample["list_running"] = first_running <= index < len(samples) - 1
    evidence = sampled_waveform_evidence(
        samples, source=source, level_a=Decimal("0.1"), level_b=Decimal("0.2"),
        width_a=width_a, width_b=width_b, repeats=repeats,
    )
    assert (evidence is not None) is (scenario in {"expected", "repeat"})
    if evidence:
        assert evidence["events_confirmed"] == repeats
        assert evidence["list_run_completed"] is True


@pytest.mark.parametrize("source,scenario", [
    ("BUS", "adjacent"), ("EXTERNAL", "adjacent"), ("BUS", "late"),
    ("EXTERNAL", "late"), ("BUS", "early_clear"), ("BUS", "wrong_width"),
    ("EXTERNAL", "status_gap"), ("BUS", "stuck"),
])
def test_sampled_list_trigger_fast_query_run_edge(source, scenario):
    # Synthetic independent current and RUN exchanges at approximately 20 ms.
    # The first A sample is followed by one idle RUN reply, not a missing LIST.
    samples = []
    for index in range(96):
        t = 0.021 + index * 0.043
        sample = {"started_s": t, "completed_s": t + 0.021,
                  "current_a": 0 if index == 0 else 0.1 if index < 48 else 0.2,
                  "list_running": 2 <= index < 95,
                  "list_status_started_s": t + 0.021, "list_status_completed_s": t + 0.042}
        if index == 0:
            sample.update(list_status_started_s=0, list_status_completed_s=0.021)
        samples.append(sample)
    if scenario == "late":
        samples[2]["list_running"] = False
    elif scenario == "early_clear":
        del samples[-8:]
        samples[-1]["list_running"] = False
    elif scenario == "wrong_width":
        for sample in samples[40:48]:
            sample["current_a"] = 0.2
    elif scenario == "status_gap":
        samples[2]["list_status_completed_s"] += 0.5
    elif scenario == "stuck":
        samples[-1]["list_running"] = True
    evidence = sampled_waveform_evidence(
        samples, source=source, level_a=Decimal("0.1"), level_b=Decimal("0.2"),
        width_a=2, width_b=2, repeats=1,
    )
    assert (evidence is not None) is (scenario == "adjacent")
    if evidence:
        assert evidence["list_run_completed"] is True
        assert evidence["events_confirmed"] == 1
        assert evidence["list_run_start_bracket"]["max_reporting_offset_s"] < 0.1


@pytest.mark.parametrize("scenario", ["observed", "wrong_order", "bad_transition",
                                      "long_transition", "missing_b", "short_a"])
def test_hold_first_trigger_uses_fixed_cc_baseline_and_bounded_transition(scenario):
    samples = []
    for index in range(22):
        t = index * 0.2
        if t < 0.4:
            current = 0.0
        elif t < (1.2 if scenario == "short_a" else 2.4):
            current = 0.1
        elif t < (3.2 if scenario == "long_transition" else 2.6):
            current = 0.35 if scenario == "bad_transition" else 0.15
        else:
            current = 0.1 if scenario == "missing_b" else 0.2
        if scenario == "wrong_order" and 0.4 <= t < 2.4:
            current = 0.2
        if scenario == "observed" and index == 2:
            current = 0.05
        samples.append({"started_s": t, "completed_s": t + 0.02, "current_a": current})
    observed = sampled_waveform_evidence(
        samples, source="HOLD", level_a=Decimal("0.1"), level_b=Decimal("0.2"),
        width_a=2, baseline_current=Decimal("0"),
    )
    assert (observed is not None) is (scenario == "observed")
    if observed:
        assert observed["events_confirmed"] == 1


@pytest.mark.parametrize("source,scenario", [
    ("HOLD", "expected"), ("HOLD", "short"), ("HOLD", "long"),
    ("TIMER", "expected"), ("TIMER", "incompatible_timing"),
    ("TIMER", "long_transition"), ("TIMER", "later_pair"),
])
def test_sampled_transient_trigger_with_query_latency(source, scenario):
    # Synthetic 150 ms current queries, 50 ms gaps and consecutive transition
    # readings. The programmed Width is not just the stable sample span.
    if source == "HOLD":
        count = 3 if scenario == "short" else 13 if scenario == "long" else 7
        currents = [0, 0, 0.05, 0.05, *([0.1] * count), 0.15, 0.15, 0.2, 0.2]
    else:
        # Each pulse in the incompatible case can fit a 2 s Width on its own,
        # but their start/end brackets cannot also fit the 5 s Interval.
        count, between = (5, 13) if scenario == "incompatible_timing" else (7, 14)
        pulse = [0.15, 0.15, *([0.1] * count), 0.15, 0.15]
        currents = [0.2, 0.2, *pulse, *([0.2] * between), *pulse, 0.2, 0.2]
        if scenario == "long_transition":
            currents[2:4] = [0.15] * 4
        elif scenario == "later_pair":
            currents = [0.2, 0.2, 0.15, 0.1, 0.15, 0.2, 0.2, *currents]
    samples = [{"started_s": index * 0.2, "completed_s": index * 0.2 + 0.15, "current_a": current}
               for index, current in enumerate(currents)]
    evidence = sampled_waveform_evidence(
        samples, source=source, level_a=Decimal("0.1"), level_b=Decimal("0.2"), width_a=2,
        interval=5 if source == "TIMER" else None, baseline_current=Decimal(0) if source == "HOLD" else None,
    )
    assert (evidence is not None) is (scenario in {"expected", "later_pair"})
    if evidence:
        assert evidence["events_confirmed"] == (2 if source == "TIMER" else 1)


@pytest.mark.parametrize("baseline", [0, 0.1, 0.2])
def test_hold_observation_dispatches_one_trigger_after_zero_fixed_baseline(
    monkeypatch, baseline,
):
    fake = TriggerFake()
    fake.range = 0.2
    fake.current = baseline
    fake.input = True
    fake.transient = True
    fake.values.update({
        "TRIG:SOUR": "HOLD", "TRIG:TIM": "1",
        "CURR:TRAN:MODE": "PULS", "CURR:TRAN:AWID": "2",
        "INP:TIM": "0", "VOLT:ON": "0.1",
        "MEAS:VOLT": "5", "MEAS:CURR": "0",
        "STAT:QUES:COND": "16384",
    })
    now = 1_000_000_000
    triggered_at = None
    query = fake.query
    write = fake.write

    def live_query(command):
        nonlocal now
        if command == "MEAS:CURR?":
            duration = (now - triggered_at) / 1e9 if triggered_at is not None else -1
            fake.values["MEAS:CURR"] = ("0" if duration < 0.4 else
                                        "0.1" if duration < 2.4 else
                                        "0.15" if duration < 2.6 else "0.2")
        reply = query(command)
        now += 150_000_000
        return reply

    def live_write(command):
        nonlocal triggered_at
        write(command)
        if command == "TRIG:IMM":
            triggered_at = now

    def live_sleep(duration):
        nonlocal now
        now += int(duration * 1e9)

    monkeypatch.setattr(fake, "query", live_query)
    monkeypatch.setattr(fake, "write", live_write)
    monkeypatch.setattr(trigger_observation, "monotonic_ns", lambda: now)
    monkeypatch.setattr(trigger_observation, "sleep", live_sleep)
    session(fake, monkeypatch)
    expected = {"function": "CC", "trigger": {"source": "HOLD"}, "fixed_cc_baseline_a": 0,
                "configuration": {**transient("pulse", "low"), "pulse_width": "2"}}
    options = dict(mode="live", resource=RESOURCE, backend="system", model_id=control.MODEL_ID,
                   expected=expected, seconds=15, confirmed=True, deadline_ns=now + 15 * 10**9)
    if baseline:
        with pytest.raises(LoadError) as error:
            trigger_observation.execute_trigger_observation(**options)
        assert error.value.code == "trigger_observation_unconfirmed"
        assert error.value.details["fixed_baseline_class"] == ("level_a" if baseline == 0.1 else "level_b")
        assert "TRIG:IMM" not in fake.calls and "INP ON" not in fake.calls
        return
    result = trigger_observation.execute_trigger_observation(**options)
    assert result["observation"]["events_confirmed"] == 1
    assert result["observation"]["fixed_baseline_class"] == "zero"
    assert result["trigger_source"] == "HOLD"
    assert fake.calls.count("TRIG:IMM") == 1
    assert "INP ON" not in fake.calls and "INP OFF" not in fake.calls


@pytest.mark.parametrize("initial,selector,scenario", [
    (0, 0, "restore"), (0.1, 0.2, "restore"), (0.2, 0.4, "restore"),
    (0.2, 60, "restore"), (0.1, 0.2, "cancel"), (3, 6, "unsafe"),
    (0.1, 0.2, "input_on"), (0.1, 0.2, "short"),
    (0.1, 0.2, "cr_led_on"), (0.1, 0.2, "cr_led_off"),
    (0.1, 0.2, "cr_led_ignored"), (0.1, 0.2, "fixed_cw"),
    (0.1, 0.2, "selected_list"),
])
def test_trigger_fixed_cc_baseline_is_saved_before_mutation_and_restored(
    monkeypatch, capsys, initial, selector, scenario,
):
    fake = TriggerFake()
    fake.current, fake.range = initial, selector
    fake.input = scenario == "input_on"
    fake.short = scenario == "short"
    if scenario.startswith("cr_led_"):
        fake.function = "RES"
        fake.values["RES:LED:STAT"] = "0" if scenario == "cr_led_off" else "1"
        if scenario == "cr_led_ignored":
            fake.ignore = "RES:LED:STAT 0"
    elif scenario == "fixed_cw":
        fake.function = "POW"
    elif scenario == "selected_list":
        fake.mode = "LIST"
    session(fake, monkeypatch)
    stop = Event()
    snapshots = []

    def handoff(original):
        assert "CURR 0" not in fake.calls
        snapshots.append(original)
        if scenario == "cancel":
            stop.set()

    args = ["set-cc", "--hardware-validation", "trigger", "--resource", RESOURCE, "--json",
            "--current", "0", "--range", "low", "--validation-settings-json",
            json.dumps({"fixed_cc_baseline": "prepare"})]
    assert cli.main(args) == 2 and not fake.calls
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "argument_error"
    assert validation_cli.main([*args, "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert plan["hardware_access"] is False and not fake.calls
    assert "RES:LED:STAT?" in plan["queries"]
    assert any(item["writes"] == ["RES:LED:STAT 0"] for item in plan["conditional_writes"])
    if scenario in {"cancel", "unsafe", "input_on", "short", "cr_led_ignored"}:
        assert validation_cli.main(args, contributor_stop=stop, settings_on_baseline=handoff) != 0
        error = json.loads(capsys.readouterr().out)["error"]
        assert not any(call.startswith(("CURR ", "CURR:RANG ", "INP ON")) for call in fake.calls)
        if scenario == "cr_led_ignored":
            assert error["code"] == "readback_mismatch"
            assert fake.values["RES:LED:STAT"] == "1" and not snapshots
            assert fake.calls.count("RES:LED:STAT 0") == 1
            assert "FUNC:MODE FIX" not in fake.calls and "FUNC CURR" not in fake.calls
        return
    assert validation_cli.main(args, contributor_stop=stop, settings_on_baseline=handoff) == 0
    prepared = json.loads(capsys.readouterr().out)["result"]
    assert prepared["input_state"] == "OFF" and fake.current == fake.range == 0
    assert (fake.mode, fake.function) == ("FIX", "CURR")
    if scenario == "cr_led_on":
        led_write = fake.calls.index("RES:LED:STAT 0")
        led_readback = fake.calls.index("RES:LED:STAT?", led_write + 1)
        assert led_write < led_readback < fake.calls.index("FUNC:MODE FIX")
        assert fake.values["RES:LED:STAT"] == "0"
    else:
        assert "RES:LED:STAT 0" not in fake.calls
    assert len(snapshots) == 1 and prepared["original_fixed_cc"] == snapshots[0]
    original = snapshots[0]
    assert Decimal(original["current_a"]) == Decimal(str(initial))
    assert Decimal(original["selector_a"]) == Decimal(str(selector))
    fake.range = 6  # Later Transient/LIST setup changes the active selector.
    restore_args = ["set-cc", "--hardware-validation", "trigger", "--resource", RESOURCE, "--json",
                    "--current", original["current_a"], "--range", original["range"],
                    "--validation-settings-json", json.dumps({"fixed_cc_baseline": "restore",
                                                               "selector_a": original["selector_a"]})]
    assert validation_cli.main(restore_args) == 0
    restored = json.loads(capsys.readouterr().out)["result"]
    assert restored["input_state"] == "OFF"
    assert (fake.current, fake.range) == (initial, selector)
    assert (fake.mode, fake.function) == ("FIX", "CURR")
    assert fake.values["RES:LED:STAT"] == "0"
    assert "INP ON" not in fake.calls


@pytest.mark.parametrize("operation,blocked_write", [
    ("transient-enable", "TRAN ON"), ("input-on", "INP ON"),
])
@pytest.mark.parametrize("after_remote", [False, True])
def test_hold_zero_baseline_drift_refuses_enable_or_input_on(monkeypatch, operation, blocked_write, after_remote):
    fake = TriggerFake()
    fake.current = 0
    session(fake, monkeypatch)
    settings = transient("pulse", "low")
    physical("trigger-configure", trigger_source="HOLD")
    physical("set-transient-cc", transient=settings)
    expected = {"function": "CC", "configuration": settings, "trigger": {"source": "HOLD"},
                "fixed_cc_baseline_a": 0}
    if operation == "input-on":
        physical("transient-enable", validation_settings=expected)
    fake.calls.clear()
    if after_remote:
        fake.after_remote = lambda device: setattr(device, "current", 0.1)
    else:
        fake.current = 0.1
    with pytest.raises(LoadError) as error:
        physical(operation, validation_settings=expected,
                 **({"confirmed": True} if operation == "input-on" else {}))
    assert error.value.code == "readback_mismatch"
    assert blocked_write not in fake.calls and not fake.input
    assert "SYST:REM" in fake.calls if after_remote else "SYST:REM" not in fake.calls


@pytest.mark.parametrize("query_ms,command_seconds,complete", [
    (20, 20, True), (150, 20, True), (150, 15, False),
])
def test_timer_observation_reserves_capture_after_guards(monkeypatch, query_ms, command_seconds, complete):
    fake = TriggerFake()
    fake.range = 0.2
    fake.input = True
    fake.transient = True
    fake.values.update({"TRIG:SOUR": "TIM", "TRIG:TIM": "5",
                        "CURR:TRAN:MODE": "PULS", "CURR:TRAN:AWID": "2",
                        "INP:TIM": "0", "MEAS:CURR": "0"})
    now = 1_000_000_000
    first_sample = None
    query = fake.query

    def live_query(command):
        nonlocal now, first_sample
        if command == "MEAS:CURR?":
            if first_sample is None:
                first_sample = now
            elapsed = (now - first_sample) / 1e9
            # Capture begins inside A. Only the following two complete
            # A pulses can count, including their final return to B.
            fake.values["MEAS:CURR"] = "0.1" if elapsed % 5 < 2 else "0.2"
        reply = query(command)
        now += query_ms * 1_000_000
        return reply

    def live_sleep(duration):
        nonlocal now
        now += int(duration * 1e9)

    monkeypatch.setattr(fake, "query", live_query)
    monkeypatch.setattr(trigger_observation, "monotonic_ns", lambda: now)
    monkeypatch.setattr(trigger_observation, "sleep", live_sleep)
    session(fake, monkeypatch)
    expected = {"function": "CC", "trigger": {"source": "TIMER", "interval_s": "5"},
                "configuration": {**transient("pulse", "low"), "pulse_width": "2"}}
    options = dict(mode="live", resource=RESOURCE, backend="system", model_id=control.MODEL_ID,
                   expected=expected, seconds=15, confirmed=True,
                   deadline_ns=now + command_seconds * 10**9 - 500_000_000)
    if complete:
        result = trigger_observation.execute_trigger_observation(**options)
        assert result["observation"]["events_confirmed"] >= 2
        assert result["samples"][-1]["completed_s"] <= 15
    else:
        with pytest.raises(LoadError) as error:
            trigger_observation.execute_trigger_observation(**options)
        assert error.value.code == "trigger_observation_unconfirmed"
    assert "TRIG:IMM" not in fake.calls and "*TRG" not in fake.calls
    assert "INP ON" not in fake.calls and "INP OFF" not in fake.calls


def test_contributor_trigger_observation_plan_and_refusal_before_visa(monkeypatch, capsys):
    fake = TriggerFake()
    session(fake, monkeypatch)
    for command in ("trigger-observe", "contributor-settings"):
        assert cli.main([command, "--json"]) == 2
        outcome = json.loads(capsys.readouterr().out)
        assert outcome["command"] is None and outcome["error"]["code"] == "argument_error"
        assert not fake.calls
    expected = {"function": "CC", "trigger": {"source": "HOLD"},
                "configuration": {**transient("pulse", "low"), "pulse_width": "2"}}
    args = ["trigger-observe", "--hardware-validation", "trigger",
            "--validation-settings-json", json.dumps(expected), "--observation-seconds", "15",
            "--resource", RESOURCE, "--json"]
    assert validation_cli.main(args) == 2 and not fake.calls
    capsys.readouterr()
    assert validation_cli.main([*args, "--confirm", "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert not plan["hardware_access"] and plan["planned_writes"] == ["SYST:REM", "TRIG:IMM"]
    assert "MEAS:CURR?" in plan["queries"] and not fake.calls
    assert validation_cli.main([*args, "--confirm"]) == 2 and not fake.calls
    capsys.readouterr()
    # Faster USB pacing must not relax the existing conservative observation budget.
    for width in ("0.001", "1"):
        expected["configuration"]["pulse_width"] = width
        args[args.index("--validation-settings-json") + 1] = json.dumps(expected)
        assert validation_cli.main([*args, "--confirm", "--dry-run"]) == 2 and not fake.calls
        assert "too short" in json.loads(capsys.readouterr().out)["error"]["message"]
    args[args.index("--observation-seconds") + 1] = "40"
    expected = {"function": "LIST", "trigger": {"source": "BUS"}, "configuration": {
        "range": "low", "repeat_count": 1, "steps": [
            {"current_a": 0.1, "slew_a_per_us": 0.1, "width_s": 20},
            {"current_a": 0.2, "slew_a_per_us": 0.1, "width_s": 20}]}}
    args[args.index("--validation-settings-json") + 1] = json.dumps(expected)
    assert validation_cli.main([*args, "--confirm", "--dry-run"]) == 2 and not fake.calls
    assert "capture deadline" in json.loads(capsys.readouterr().out)["error"]["message"]


@pytest.mark.parametrize("connection", ["usb", "asrl"])
@pytest.mark.parametrize("source,scenario,query_ms,phase_ms,wake_lag_ms,width_a_ms,repeats", [
    ("BUS", "input_drop", 150, 0, 0, 2000, 1), ("BUS", "completed", 150, 0, 0, 2000, 1),
    ("BUS", "stuck", 150, 0, 0, 2000, 1), ("EXTERNAL", "completed", 150, 0, 0, 2000, 1),
    ("EXTERNAL", "stuck", 150, 0, 0, 2000, 1), ("BUS", "identity", 150, 0, 0, 2000, 1),
    ("BUS", "open_failure", 150, 0, 0, 2000, 1), ("BUS", "range_mismatch", 150, 0, 0, 2000, 1),
    ("EXTERNAL", "step_mismatch", 150, 0, 0, 2000, 1),
    ("BUS", "completed", 20, 0, 0, 2000, 1),
    ("EXTERNAL", "completed", 20, 0, 0, 2000, 1), ("EXTERNAL", "completed", 20, 1, 0, 2000, 1),
    ("EXTERNAL", "completed", 20, 190, 0, 2000, 1), ("EXTERNAL", "completed", 20, 249, 0, 2000, 1),
    ("BUS", "stuck", 20, 0, 0, 2000, 1), ("EXTERNAL", "missing", 20, 0, 0, 2000, 1),
    ("BUS", "early_end", 20, 0, 0, 2000, 1), ("BUS", "late_run", 20, 0, 0, 2000, 1),
    ("BUS", "wrong_width", 20, 0, 0, 2000, 1), ("BUS", "slow_gap", 20, 0, 0, 2000, 1),
    ("EXTERNAL", "fault", 20, 0, 0, 2000, 1), ("BUS", "oversleep", 20, 0, 0, 2000, 1),
    # Normal scheduler wake-up delay, not a query timeout or deadline overrun.
    ("BUS", "completed", 20, 0, 5, 2000, 1),
    ("BUS", "completed", 20, 0, 6, 2000, 1),
    ("EXTERNAL", "completed", 20, 0, 5, 2000, 1),
    ("EXTERNAL", "completed", 20, 0, 6, 2000, 1),
    ("EXTERNAL", "completed", 20, 190, 6, 2000, 1),
    ("EXTERNAL", "completed", 20, 249, 5, 2000, 1),
    ("EXTERNAL", "completed", 20, 249, 6, 2000, 1),
    ("BUS", "completed", 20, 0, 0, 1901, 1),
    ("EXTERNAL", "completed", 20, 249, 6, 1901, 1),
    ("BUS", "completed", 20, 0, 6, 2000, 2),
    ("EXTERNAL", "completed", 20, 249, 6, 2000, 2),
])
def test_automatic_list_observation_requires_input_and_run_completion(
        monkeypatch, capsys, connection, source, scenario, query_ms, phase_ms, wake_lag_ms, width_a_ms, repeats):
    fake = TriggerFake()
    fake.range = 6
    fake.mode = "LIST"
    fake.input = True
    fake.values["TRIG:SOUR"] = "BUS" if source == "BUS" else "EXT"
    fake.values["LIST:COUN"] = str(repeats)
    fake.values["MEAS:CURR"] = "0"
    steps = [{"current_a": 0.1, "slew_a_per_us": 0.1, "width_s": width_a_ms / 1000},
             {"current_a": 0.2, "slew_a_per_us": 0.1, "width_s": 2}]
    fake.list_steps = {f"LIST:{stem}? {index}": str(step[key])
                       for index, step in enumerate(steps, 1)
                       for stem, key in (("LEV", "current_a"), ("SLEW", "slew_a_per_us"), ("WID", "width_s"))}
    now = 1_000_000_000
    observation_seconds = 20 if repeats > 1 else 15
    deadline_ns = now + (observation_seconds - 1) * 1_000_000_000
    dwell_ns = (width_a_ms + 2000) * 1_000_000
    total_ns = dwell_ns * repeats
    independent_edges = wake_lag_ms or width_a_ms != 2000 or repeats > 1
    waits = []
    triggered = None
    current_reads = 0
    query = fake.query
    write = fake.write

    def observe_query(command):
        nonlocal now, triggered, current_reads
        if scenario == "identity" and command == "*IDN?":
            return "ITECH Ltd,IT8800,SYNTHETIC,1.0"
        if scenario == "range_mismatch" and command == "LIST:RANG?":
            return "61"
        if scenario == "step_mismatch" and command == "LIST:SLEW? 1":
            return "0.5"
        if command == "MEAS:CURR?":
            current_reads += 1
            if source == "EXTERNAL" and current_reads == 2 and scenario != "missing":
                triggered = now + phase_ms * 1_000_000
            if scenario == "completed" and query_ms == 150 and triggered is not None:
                # Model the two bounded transition readings with sequential
                # 150 ms Current/RUN exchanges and a four-second LIST.
                elapsed = now - triggered
                fake.values["MEAS:CURR"] = ("0" if elapsed < 300_000_000 else
                                           "0.06" if elapsed < 600_000_000 else
                                           "0.1" if elapsed < 2_100_000_000 else
                                           "0.15" if elapsed < 2_400_000_000 else "0.2")
            else:
                width_a_ns = 1_250_000_000 if scenario == "wrong_width" else width_a_ms * 1_000_000
                elapsed = now - triggered if triggered is not None else -1
                fake.values["MEAS:CURR"] = ("0" if elapsed < 0 else "0.2" if elapsed >= total_ns else
                                           "0.1" if elapsed % dwell_ns < width_a_ns else "0.2")
        if command == "STAT:QUES:COND?":
            # Synthetic fast-query instrument: current and RUN readbacks
            # update on separate clocks, with unequal start/end offsets.
            run_start_ns = (120_000_000 if independent_edges else 180_000_000) if query_ms == 20 else 0
            run_end_ns = total_ns + (50_000_000 if query_ms == 20 else 0)
            if scenario == "late_run":
                run_start_ns = 2_400_000_000
            if scenario == "early_end":
                run_end_ns = 3_000_000_000
            running = (triggered is not None and now - triggered >= run_start_ns
                       and (scenario == "stuck" or now - triggered < run_end_ns))
            raw = 128 if running else 0
            if scenario == "fault" and current_reads >= 3:
                raw |= 2  # OC
            fake.values["STAT:QUES:COND"] = str(raw)
        response = query(command)
        if scenario == "input_drop" and fake.remote and command == "LIST:WID? 2":
            fake.input = False
        query_cost_ms = 21 if independent_edges else query_ms + (current_reads % 3 if query_ms == 20 else 0)
        now += query_cost_ms * 1_000_000
        if scenario == "slow_gap" and command == "MEAS:CURR?" and current_reads == 5:
            now += 600_000_000
        return response

    def observe_write(command):
        nonlocal triggered
        write(command)
        if command == "*TRG":
            triggered = now

    def advance_time(seconds):
        nonlocal now
        duration_ns = round(seconds * 1_000_000_000)
        assert duration_ns > 0
        assert now + duration_ns + 450_000_000 < deadline_ns
        waits.append(duration_ns)
        now = deadline_ns if scenario == "oversleep" else now + duration_ns + wake_lag_ms * 1_000_000

    monkeypatch.setattr(trigger_observation, "sleep", advance_time)
    monkeypatch.setattr(fake, "query", observe_query)
    monkeypatch.setattr(fake, "write", observe_write)
    monkeypatch.setattr(trigger_observation, "monotonic_ns", lambda: now)
    resource = RESOURCE
    connection_args = []
    opened_asrl = []
    if connection == "asrl":
        resource = "ASRL999::INSTR"
        connection_args = ["--validation-connection", "asrl", "--serial-baud-rate", "9600"]

        @contextmanager
        def open_fake_asrl(address, overrides, *, contributor):
            opened_asrl.append((address, overrides, contributor))
            if scenario == "open_failure":
                raise LoadError("visa_open_failed", "Synthetic open failure.", 3)
            yield fake, {"manufacturer": "FAKE", "library": "FAKE"}

        monkeypatch.setattr(visa, "open_asrl_session", open_fake_asrl)
        monkeypatch.setattr(control, "open_session", lambda *_, **__: pytest.fail("Used USB for ASRL"))
    else:
        session(fake, monkeypatch)
        if scenario == "open_failure":
            def refuse_open(_resource, *, query_delay_s):
                raise LoadError("visa_open_failed", "Synthetic open failure.", 3)

            monkeypatch.setattr(control, "open_session", refuse_open)
    expected = {"function": "LIST", "trigger": {"source": source},
                "configuration": {"range": "low", "repeat_count": repeats, "steps": steps}}
    args = ["trigger-observe", "--hardware-validation", "trigger",
            "--validation-settings-json", json.dumps(expected), "--observation-seconds", str(observation_seconds),
            "--deadline-ns", str(deadline_ns), "--confirm",
            "--resource", resource, "--json", *connection_args]
    code = validation_cli.main(args)
    result = json.loads(capsys.readouterr().out)
    if connection == "asrl":
        assert opened_asrl == [(resource, {"baud_rate": 9600}, True)]
        if code == 0:
            assert result["result"]["transport"] == "asrl"
    if scenario in {"identity", "open_failure", "range_mismatch", "step_mismatch"}:
        assert code != 0
        error = result["error"]
        assert error["code"] == {"identity": "identity_mismatch", "open_failure": "visa_open_failed",
                                 "range_mismatch": "readback_mismatch", "step_mismatch": "readback_mismatch"}[scenario]
        details = error["details"]
        assert details["observation_phase"] == "preflight"
        assert details["software_trigger_write_attempted"] is False
        assert details["software_trigger_write_confirmed"] is False
        assert details["sample_count"] == 0
        if scenario in {"range_mismatch", "step_mismatch"}:
            assert details["query"] == ("LIST:RANG?" if scenario == "range_mismatch" else "LIST:SLEW? 1")
            assert Decimal(details["observed"]) == (Decimal(61) if scenario == "range_mismatch" else Decimal("0.5"))
            assert Decimal(details["expected"]) == (Decimal(6) if scenario == "range_mismatch" else Decimal("0.1"))
            if scenario == "step_mismatch":
                assert details["step"] == 1
        assert not any(call in {"*TRG", "TRIG:IMM", "INP ON", "INP OFF"} for call in fake.calls)
        return
    if scenario == "completed":
        assert code == 0
        evidence = result["result"]["observation"]
        assert evidence["list_run_completed"] is True
        assert evidence["events_confirmed"] == repeats
        assert evidence["list_run_bracket"]["uncertainty_s"] <= min(0.5, width_a_ms / 4000)
        assert now >= triggered + total_ns
        if query_ms == 20:
            samples = result["result"]["samples"][1:]  # Baseline precedes dispatch.
            assert waits
            cycle_s = (total_ns // ((total_ns + 249_999_999) // 250_000_000)) / 1e9
            wake_s = wake_lag_ms / 1000
            origin = samples[0]["started_s"]
            # Bound wake-up error relative to the original schedule, not
            # merely adjacent intervals that could hide accumulating drift.
            for index, row in enumerate(samples):
                scheduled = origin + index * cycle_s
                assert row["started_s"] == pytest.approx(scheduled + (wake_s if index else 0), abs=1e-9)
                assert row["list_status_started_s"] == pytest.approx(
                    scheduled + cycle_s - 0.05 + wake_s, abs=1e-9)
        else:
            assert not waits  # An overrun re-anchors without extra waits or expired queries.
            samples = result["result"]["samples"][1:]
            for index, row in enumerate(samples):
                assert row["completed_s"] - row["started_s"] == pytest.approx(0.15)
                assert row["list_status_started_s"] == pytest.approx(row["completed_s"])
                assert row["list_status_completed_s"] - row["list_status_started_s"] == pytest.approx(0.15)
                if index:
                    assert row["started_s"] == pytest.approx(samples[index - 1]["list_status_completed_s"])
    else:
        assert code != 0
        assert result["error"]["code"] == ("input_not_on" if scenario == "input_drop"
                                            else "trigger_observation_unconfirmed")
        details = result["error"]["details"]
        assert details["trigger_source"] == source
        assert details["sample_count"] == len(details["samples"])
        assert details["software_trigger_write_attempted"] is (source == "BUS" and scenario != "input_drop")
        assert details["software_trigger_write_confirmed"] is details["software_trigger_write_attempted"]
        assert details["observation_phase"] in ("preflight", "baseline", "dispatch", "waveform")
    if scenario == "oversleep":
        assert waits and now >= deadline_ns
        assert fake.calls.count("STAT:QUES:COND?") == 1  # No RUN query after the cutoff.
    assert "MEAS:CURR?" in fake.calls
    assert fake.calls.count("*TRG") == int(source == "BUS" and scenario != "input_drop")
    assert not any(call in {"INP ON", "INP OFF"} for call in fake.calls)


@pytest.mark.parametrize("function,sources", [
    ("CC", ("MANUAL", "BUS", "HOLD", "TIMER", "EXTERNAL")),
    ("CV", ("BUS",)),
    ("CR", ("HOLD",)),
    ("CW", ("TIMER",)),
    ("LIST", ("BUS", "EXTERNAL")),
])
def test_trigger_setup_shares_sources_across_all_simulated_functions(function, sources):
    simulator = ControlSimulator()

    def execute(command, mode="simulate", **arguments):
        return control.execute(command, mode=mode, simulator=simulator, **arguments)

    assert execute("trigger-status") == {"source": "HOLD", "interval_s": "0.01", "state_source": "simulate"}
    if function == "LIST":
        execute("set-list-cc", list_configuration=list_configuration())
        prefix = "list"
    else:
        execute(f"set-transient-{function.lower()}", transient=transient("pulse", function=function))
        execute("transient-enable")
        prefix = "transient"
    for source in sources:
        kwargs = {"trigger_interval": "0.125000000000000001"} if source == "TIMER" else {}
        settings = execute("trigger-configure", trigger_source=source, **kwargs)
        assert settings["source"] == source and not simulator.input_on
        execute("input-on", confirmed=True)
        with pytest.raises(LoadError, match="confirmed OFF"):
            execute("trigger-configure", trigger_source="BUS")
        before = execute(f"{prefix}-status")
        if source in {"MANUAL", "TIMER", "EXTERNAL"}:
            with pytest.raises(LoadError) as error:
                execute(f"{prefix}-trigger")
            assert error.value.code == "unsafe_trigger_source"
            assert execute(f"{prefix}-status") == before
        else:
            assert execute(f"{prefix}-trigger")["last_trigger"]["source"] == "software"
        assert execute("trigger-status") == settings
        execute("input-off")
    expected_interval = "0.125000000000000001" if "TIMER" in sources else "0.01"
    assert execute("trigger-status")["interval_s"] == expected_interval


@pytest.mark.parametrize("source,interval", [
    ("other", None), ("TIMER", None), ("TIMER", True), ("TIMER", "NaN"),
    ("TIMER", "0.00999999999999999999"), ("TIMER", "999.99000000000000001"),
    ("BUS", "1"),
])
def test_trigger_setup_bad_parameters_are_rejected_without_simulation_change(source, interval):
    simulator = ControlSimulator()
    before = control.execute("trigger-status", mode="simulate", simulator=simulator)
    with pytest.raises(LoadError):
        control.execute("trigger-configure", mode="simulate", simulator=simulator,
                        trigger_source=source, trigger_interval=interval)
    assert control.execute("trigger-status", mode="simulate", simulator=simulator) == before
    assert simulator.input_on is False


def test_trigger_setup_dry_run_and_stop_preserve_input_and_configuration():
    simulator, stop = ControlSimulator(), Event()
    simulator.input_on = True
    stop.set()
    preview = control.execute("trigger-configure", mode="dry-run", simulator=simulator, stop=stop,
                              trigger_source="TIMER", trigger_interval="999.99")
    assert preview == {"command": "trigger-configure", "hardware_access": False,
                       "source": "TIMER", "interval_s": "999.99"}
    assert (simulator.trigger_source, simulator.input_on) == ("HOLD", True)
    simulator.input_on = False
    with pytest.raises(LoadError) as error:
        control.execute("trigger-configure", mode="simulate", simulator=simulator,
                        stop=stop, trigger_source="BUS")
    assert error.value.code == "stopping" and simulator.trigger_source == "HOLD"


@pytest.mark.parametrize("fault", [None, "input", "remote", "snapshot", "write", "interval", "source"])
def test_trigger_physical_snapshot_write_and_restore(monkeypatch, fault):
    fake = TriggerFake()
    session(fake, monkeypatch)
    original = physical("trigger-status")
    assert original["source"] == "EXTERNAL" and original["interval_s"] == "0.375"
    assert all("?" in command for command in fake.calls)
    fake.calls.clear()
    if fault is not None:
        if fault == "input":
            fake.input = True
        elif fault == "remote":
            fake.after_remote = lambda device: setattr(device, "input", True)
        elif fault == "snapshot":
            fake.values["TRIG:SOUR"] = "UNKNOWN"
        elif fault == "write":
            fake.write_fail = "TRIG:TIM 0.25"
        elif fault == "source":
            fake.ignore = "TRIG:SOUR TIM"
        else:
            fake.ignore = "TRIG:TIM 0.25"
        with pytest.raises(LoadError) as error:
            physical("trigger-configure", trigger_source="TIMER", trigger_interval="0.25")
        expected = {"input": [], "remote": ["SYST:REM"], "snapshot": [],
                    "write": ["SYST:REM", "TRIG:TIM 0.25"],
                    "interval": ["SYST:REM", "TRIG:TIM 0.25"],
                    "source": ["SYST:REM", "TRIG:TIM 0.25", "TRIG:SOUR TIM"]}[fault]
        assert [command for command in fake.calls if "?" not in command] == expected
        if fault in {"interval", "source"}:
            assert error.value.details["trigger_readbacks"] == (
                {"source": "UNCONFIRMED", "interval_s": "MISMATCH"} if fault == "interval" else
                {"source": "MISMATCH", "interval_s": "CONFIRMED"}
            )
        return
    result = physical("trigger-configure", trigger_source="TIMER", trigger_interval="0.25")
    assert result["source"] == "TIMER" and result["interval_s"] == "0.25"
    assert fake.calls.index("TRIG:TIM?") < fake.calls.index("SYST:REM")
    assert [cmd for cmd in fake.calls if "?" not in cmd] == ["SYST:REM", "TRIG:TIM 0.25", "TRIG:SOUR TIM"]
    restored = physical("trigger-configure", trigger_source=original["source"],
                        trigger_interval=original["interval_s"])
    assert restored == original and not fake.input
    # MANUAL must remain a readable/restorable OFF setting, even though
    # powered contributor MANUAL validation is not open.
    manual = physical("trigger-configure", trigger_source="MANUAL")
    assert manual["source"] == "MANUAL" and manual["input_state"] == "OFF"
    assert physical("trigger-status")["source"] == "MANUAL"
    assert physical("trigger-configure", trigger_source=original["source"],
                    trigger_interval=original["interval_s"]) == original


@pytest.mark.parametrize("scope", [None, "transient-cc", "trigger"])
@pytest.mark.parametrize("timer,mode,code", [
    ("1", "FIX", "input_timer_enabled"),
    ("0", "LIST", "list_selected"),
])
def test_transient_setup_shares_live_safety_guards(monkeypatch, scope, timer, mode, code):
    fake = TriggerFake()
    fake.values["INP:TIM"] = timer
    fake.mode = mode
    session(fake, monkeypatch)

    with pytest.raises(LoadError) as error:
        control.execute("set-transient-cc", resource=RESOURCE, hardware_validation=scope,
                        transient=transient("pulse", range_name="low"))
    assert error.value.code == code
    assert fake.calls and all("?" in call for call in fake.calls)
    assert not fake.input and fake.mode == mode and fake.values["INP:TIM"] == timer


def prepare_native_trigger(monkeypatch, function, source):
    fake = TriggerFake()
    session(fake, monkeypatch)
    physical("trigger-configure", trigger_source=source)
    if function == "LIST":
        settings = list_configuration()
        physical("set-list-cc", list_configuration=settings)
        trigger_command = "list-trigger"
    else:
        settings = transient("pulse", function=function)
        physical(f"set-transient-{function.lower()}", transient=settings)
        trigger_command = "transient-trigger"
    expected = {"function": function, "configuration": settings, "trigger": {"source": source}}
    if function != "LIST":
        physical("transient-enable", validation_settings=expected)
    return fake, trigger_command, expected


@pytest.mark.parametrize("function,source,scpi", [
    ("CC", "HOLD", "TRIG:IMM"), ("CV", "BUS", "*TRG"), ("CR", "HOLD", "TRIG:IMM"),
    ("CW", "BUS", "*TRG"), ("LIST", "BUS", "*TRG"),
])
def test_native_trigger_scpi_dispatch_and_off(monkeypatch, function, source, scpi):
    fake, trigger_command, expected = prepare_native_trigger(monkeypatch, function, source)
    assert physical("input-on", confirmed=True, validation_settings=expected)["input_state"] == "ON"
    fake.calls.clear()
    if function == "LIST":
        fake.values["LIST:COUN"] = "2"
        with pytest.raises(LoadError, match="differs"):
            physical(trigger_command, validation_settings=expected)
        assert all("?" in cmd for cmd in fake.calls)
        fake.values["LIST:COUN"] = "1"
        fake.calls.clear()
    result = physical(trigger_command, validation_settings=expected)
    assert result["waveform_completion_known"] is False
    assert [cmd for cmd in fake.calls if "?" not in cmd] == ["SYST:REM", scpi]
    assert physical("input-off")["input_state"] == "OFF"
    physical("list-exit" if function == "LIST" else "transient-disable")
    assert not fake.input and fake.mode == "FIX" and not fake.transient


@pytest.mark.parametrize("function,last_read", [("CC", "INP:TIM?"), ("LIST", "LIST:WID? 2")])
@pytest.mark.parametrize("trigger", [False, True])
def test_native_trigger_rechecks_input_after_settings_readback(monkeypatch, function, last_read, trigger):
    fake, trigger_command, expected = prepare_native_trigger(monkeypatch, function, "BUS")
    if trigger:
        physical("input-on", confirmed=True, validation_settings=expected)
    fake.calls.clear()
    original_query = fake.query

    def query(command):
        response = original_query(command)
        if command == last_read and "SYST:REM" in fake.calls:
            fake.input = not trigger
        return response

    monkeypatch.setattr(fake, "query", query)
    with pytest.raises(LoadError) as error:
        if trigger:
            physical(trigger_command, validation_settings=expected)
        else:
            physical("input-on", confirmed=True, validation_settings=expected)
    assert error.value.code == ("input_not_on" if trigger else "input_not_off")
    assert [command for command in fake.calls if "?" not in command] == ["SYST:REM"]


@pytest.mark.parametrize("operation,previous_write,last_read,blocked_write", [
    ("set-list-cc", None, "FUNC?", "SYST:REM"),
    ("set-list-cc", "LIST:WID 2,0.002", "INP:SHOR:STAT?", "FUNC:MODE LIST"),
    ("list-exit", "SYST:REM", "FUNC?", "FUNC:MODE FIX"),
])
def test_native_list_rechecks_off_before_mode_writes(
    monkeypatch, operation, previous_write, last_read, blocked_write,
):
    fake = TriggerFake()
    session(fake, monkeypatch)
    settings = list_configuration()
    arguments = {"list_configuration": settings} if operation == "set-list-cc" else {}
    if operation == "list-exit":
        physical("set-list-cc", list_configuration=settings)
    fake.calls.clear()
    original_query = fake.query

    def query(command):
        response = original_query(command)
        if command == last_read and (previous_write is None or previous_write in fake.calls):
            fake.input = True
        return response

    monkeypatch.setattr(fake, "query", query)
    with pytest.raises(LoadError) as error:
        physical(operation, **arguments)
    assert error.value.code == "input_not_off"
    assert blocked_write not in fake.calls


def test_native_list_setup_reports_selected_mode_after_settings_mismatch(monkeypatch):
    fake = TriggerFake()
    session(fake, monkeypatch)

    def mismatch_after_select(device, command):
        if command == "FUNC:MODE LIST":
            device.values["LIST:COUN"] = "2"

    fake.after_write = mismatch_after_select
    with pytest.raises(LoadError) as error:
        physical("set-list-cc", list_configuration=list_configuration())
    assert error.value.code == "readback_mismatch"
    assert error.value.details["list_selected"] is True
    assert not fake.input and fake.mode == "LIST"


def test_trigger_cli_and_native_refusals_do_not_open_visa(monkeypatch, capsys):
    monkeypatch.setattr(control, "open_session", lambda *_, **__: pytest.fail("VISA opened"))
    for command, args in [("trigger-status", []), ("trigger-configure", ["--source", "BUS"])]:
        assert cli.main([command, *args, "--json", "--resource", "TCPIP0::unsupported.invalid::INSTR",
                         "--validation-allow-pending-live-support"]) == 2
        assert json.loads(capsys.readouterr().out)["error"]["code"] == "invalid_resource"
    assert cli.main(["trigger-configure", "--dry-run", "--source", "timer",
                     "--interval-s", "0.12500000000000001", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["interval_s"] == "0.12500000000000001"
    for source in ("MANUAL", "TIMER", "EXTERNAL"):
        setup = {"source": source}
        if source == "TIMER":
            setup["interval_s"] = 1
        with pytest.raises(LoadError, match="HOLD or BUS"):
            physical("list-trigger", validation_settings={"function": "LIST",
                     "configuration": list_configuration(), "trigger": setup})
    with pytest.raises(LoadError) as manual:
        physical("input-on", confirmed=True, validation_settings={
            "function": "CC", "configuration": transient("pulse"),
            "trigger": {"source": "MANUAL"},
        })
    assert manual.value.code == "unsupported_live_scope"
    with pytest.raises(LoadError, match="finite LIST repeats"):
        physical("set-list-cc", list_configuration=list_configuration(repeat_count=65536))


def test_product_finite_list_cycle_and_slot_readback(monkeypatch):
    fake = TriggerFake()
    slots = {}

    def slot_write(device, command):
        if command == "LIST:SAV 1" and device.mode == "LIST":
            slots[1] = device.list_steps.copy()
        elif command == "LIST:RCL 1" and device.mode == "FIX":
            device.list_steps = slots[1].copy()

    fake.after_write = slot_write
    session(fake, monkeypatch)

    def product(command, **args):
        result = control.execute(command, resource=RESOURCE, **args)
        assert "validation_only" not in result
        return result

    assert product("trigger-configure", trigger_source="BUS")["source"] == "BUS"
    assert product("set-list-cc", list_configuration=list_configuration())["input_state"] == "OFF"
    saved = product("list-save", slot=1)
    assert saved["save_dispatched"] and saved["input_state"] == "OFF"
    assert saved["configuration"]["steps"][0]["current_a"] == 1
    product("list-exit")
    alternate = list_configuration()
    alternate["steps"][0]["current_a"] = 3
    product("set-list-cc", list_configuration=alternate)
    assert product("list-status")["configuration"]["steps"][0]["current_a"] == 3
    recalled = product("list-recall", slot=1)
    assert recalled["recall_dispatched"] and recalled["configuration_readback"]
    assert recalled["configuration"]["steps"][0]["current_a"] == 1
    assert product("input-on", confirmed=True)["input_state"] == "ON"
    assert product("list-trigger")["waveform_completion_known"] is False
    assert "*TRG" in fake.calls
    assert product("input-off")["input_state"] == "OFF"
    product("list-exit")
    assert fake.mode == "FIX" and not fake.input
    fake.calls.clear()
    with pytest.raises(LoadError):
        product("set-list-cc", list_configuration=list_configuration(repeat_count=65536))
    assert all("?" in call for call in fake.calls)
