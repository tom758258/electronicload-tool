"""Offline workflow timing, measurement, CSV and safety contracts."""

import csv
import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import TIMEOUT_MAX, Event

import pytest

from electronicload_tool_cli.cli import main
from electronicload_tool_core import control, workflow_csv, workflows
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.simulator import ControlSimulator
from test_control_core import RESOURCE
from scripts.workflow_validation import main as maintain_main
from test_hardware_validation import ValidationFake


class Clock(Event):
    def __init__(self):
        super().__init__()
        self.now = 0.0

    def wait(self, timeout=None):
        if timeout > TIMEOUT_MAX:
            raise OverflowError("Timeout exceeds the platform wait limit.")
        if not self.is_set():
            self.now += timeout
        return self.is_set()


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(workflows, "monotonic", lambda: clock.now)
    monkeypatch.setattr(workflows, "monotonic_ns", lambda: int(clock.now * 10**9))
    monkeypatch.setattr(control, "monotonic", lambda: clock.now)
    monkeypatch.setattr(control, "sleep", clock.wait)
    return clock


class RecordingLoad(ControlSimulator):
    def __init__(self, replies=None):
        super().__init__()
        self.replies = {key: iter(values) for key, values in (replies or {}).items()}
        self.io = []

    def query(self, command):
        self.io.append(command)
        if command in self.replies:
            reply = next(self.replies[command])
            if isinstance(reply, Exception):
                raise reply
            return reply
        return super().query(command)

    def write(self, command):
        self.io.append(command)
        super().write(command)


def run(command, simulator, clock, **arguments):
    return workflows.execute(command, mode="simulate", arguments=arguments,
                             simulator=simulator, stop=clock)


def test_measure_log_cadence_and_csv_never_change_existing_input(clock, tmp_path):
    load = RecordingLoad()
    load.input_on = True
    load.current_a = 0.5
    path = tmp_path / "logs" / "readings.csv"
    result = run("measure-log", load, clock, interval_s=0.5, count=3, csv=str(path))
    assert len(result["samples"]) == 3
    assert {key: value for key, value in result.items() if key != "samples"} == {
        "stop_reason": "completed", "sample_count": 3, "elapsed_s": 1,
        "retained_sample_count": 3, "samples_truncated": False,
        "last_measurement": {"voltage_v": 12, "current_a": 0.5, "power_w": 6},
        "csv_written": True,
    }
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [float(row["elapsed_s"]) for row in rows] == [0, 0.5, 1]
    assert [row["sample_index"] for row in rows] == ["1", "2", "3"]
    assert set(rows[0]) == {"sample_index", "elapsed_s", "voltage_v", "current_a", "power_w"}
    assert result["samples"] == [{key: float(value) for key, value in row.items()} for row in rows]
    assert load.input_on and all(query.endswith("?") for query in load.io)


@pytest.mark.parametrize(("operator", "expected"), [("le", "condition_met"), ("lt", "timeout")])
def test_measure_until_reads_only_selected_quantity_and_has_a_deadline(clock, operator, expected):
    load = RecordingLoad({"MEAS:VOLT?": ["5", "4.5"]})
    load.input_on = True
    arguments = dict(interval_s=1, timeout_s=2, metric="voltage", operator=operator, threshold=4.5)
    if expected == "timeout":
        with pytest.raises(LoadError) as failed:
            run("measure-until", load, clock, **arguments)
        assert failed.value.code == "workflow_timeout"
        result = failed.value.details
        assert result["elapsed_s"] == 2
    else:
        result = run("measure-until", load, clock, **arguments)
        assert result["elapsed_s"] == 1
    assert result["stop_reason"] == expected and result["sample_count"] == 2
    assert result["last_measurement"] == {"voltage_v": 4.5}
    assert load.input_on and load.io == ["*IDN?", "MEAS:VOLT?", "MEAS:VOLT?"]


def test_periodic_sampling_skips_missed_intervals(clock, tmp_path):
    class SlowFirstReading(RecordingLoad):
        def query(self, command):
            if command == "MEAS:VOLT?" and command not in self.io:
                clock.now += 1.25
            return super().query(command)

    path = tmp_path / "slow.csv"
    run("measure-log", SlowFirstReading(), clock, interval_s=1, count=3, csv=str(path))
    with path.open(encoding="utf-8", newline="") as file:
        assert [float(row["elapsed_s"]) for row in csv.DictReader(file)] == [1.25, 2, 3]


@pytest.mark.parametrize(("duration", "count"), [(2, 2), (0.0005, 1)])
def test_measure_log_duration_ends_without_sampling_at_deadline(clock, duration, count):
    load = RecordingLoad()
    load.input_on = True
    result = run("measure-log", load, clock, interval_s=1, duration_s=duration)
    assert result["stop_reason"] == "duration_elapsed" and result["elapsed_s"] == duration
    assert result["sample_count"] == load.io.count("MEAS:VOLT?") == count
    assert load.input_on and all(query.endswith("?") for query in load.io)


@pytest.mark.parametrize("csv_enabled", [False, True])
def test_extended_measure_log_retains_tail_and_exports_every_sample(clock, tmp_path, csv_enabled):
    path = tmp_path / "long.csv"
    arguments = {"csv": str(path)} if csv_enabled else {}
    load = ControlSimulator()
    result = run("measure-log", load, clock, interval_s=1, count=10_003, **arguments)
    assert result["stop_reason"] == "completed" and result["elapsed_s"] == 10_002
    assert result["sample_count"] == 10_003
    assert result["retained_sample_count"] == 10_000 and result["samples_truncated"]
    assert [row["sample_index"] for row in result["samples"]] == list(range(4, 10_004))
    if csv_enabled:
        assert result["csv_written"]
        with path.open(encoding="utf-8", newline="") as file:
            assert [int(row["sample_index"]) for row in csv.DictReader(file)] == list(range(1, 10_004))


class PhysicalMeasurementLoad(ValidationFake):
    query_delay = 0

    def __init__(self):
        super().__init__()
        self.range, self.current = 0.1, 0.1
        self.voltage = "12"

    def query(self, command):
        values = {"MEAS:VOLT?": self.voltage, "MEAS:CURR?": str(self.current if self.input else 0),
                  "FETC:POW?": "1.2" if self.input else "0"}
        if command in values:
            self.calls.append(command)
            if command in self.response_errors:
                raise self.response_errors[command]
            return values[command]
        return super().query(command)


@pytest.fixture
def physical_measurement(monkeypatch):
    load = PhysicalMeasurementLoad()

    @contextmanager
    def opener(resource, *, query_delay_s):
        assert resource == RESOURCE
        yield load, {"manufacturer": "FAKE", "library": "FAKE"}

    monkeypatch.setattr(workflows, "open_session", opener)
    return load


@pytest.mark.parametrize(("mode", "input_control", "initial_on"), [
    ("simulate", "maintain", False), ("simulate", "automatic", False),
    ("live", "maintain", False), ("live", "maintain", True), ("live", "automatic", False),
])
@pytest.mark.parametrize("command", ["measure-log", "measure-until"])
def test_measurement_csv_writes_all_samples_beyond_retention(
        clock, tmp_path, physical_measurement, monkeypatch, mode, input_control, initial_on, command):
    automatic = input_control == "automatic"
    fake = physical_measurement
    fake.input = initial_on
    simulator = ControlSimulator()
    simulator.current_a = 0.1
    query = simulator.query
    voltage = "12"

    def sample_voltage(text):
        return voltage if text == "MEAS:VOLT?" else query(text)

    simulator.query = sample_voltage
    path = tmp_path / "all-samples.csv"
    batch_written = Event()
    batch_size = 64
    if mode == "live":
        # Virtual time produces rows without real VISA delays. Let the real CSV
        # writer finish each batch before producing the next one, independently
        # of host scheduling. Queue-full and stalled writes have separate tests.
        original_write = csv.DictWriter.writerow

        def observe_write(writer, row):
            written = original_write(writer, row)
            index = row["sample_index"]
            if isinstance(index, int) and index % batch_size == 0:
                batch_written.set()
            return written

        monkeypatch.setattr(csv.DictWriter, "writerow", observe_write)

    def progress(row):
        nonlocal voltage
        index = row["sample_index"]
        if index == 10_000 and command == "measure-until":
            voltage = fake.voltage = "13"
        if mode == "live" and index > 1 and (index - 1) % batch_size == 0:
            assert batch_written.wait(5), "CSV writer did not finish the previous batch"
            batch_written.clear()

    args = ({"count": 10_003} if command == "measure-log" else
            {"metric": "voltage", "operator": "ge", "threshold": 13, "window_size": 3})
    result = workflows.execute(command, mode=mode, stop=clock, on_sample=progress,
                               **({"simulator": simulator} if mode == "simulate" else {"resource": RESOURCE}),
                               arguments={**args, "interval_s": 0.01, "input_control": input_control,
                                          "confirm_input_on": automatic, "csv": str(path)})
    assert result["stop_reason"] == ("completed" if command == "measure-log" else "condition_met")
    assert result["sample_count"] == 10_003 and result["retained_sample_count"] == 10_000
    assert result["samples_truncated"] and result["csv_written"]
    assert [row["sample_index"] for row in result["samples"]] == list(range(4, 10_004))
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [int(row["sample_index"]) for row in rows] == list(range(1, 10_004))
    assert [float(row["voltage_v"]) for row in rows] == (
        [12] * 10_003 if command == "measure-log" else [12] * 10_000 + [13] * 3)
    if command == "measure-log":
        current = 0.1 if automatic or initial_on else 0
        assert all(float(row["current_a"]) == current for row in rows)
        assert all(float(row["power_w"]) == pytest.approx(12 * current) for row in rows)
    if automatic:
        assert result["cleanup"]["off_confirmed"]
        if mode == "live":
            assert fake.calls[-2:] == ["INP OFF", "INP:STAT?"]
    else:
        assert all(call.endswith("?") for call in fake.calls)
    assert not simulator.input_on and fake.input == initial_on
    if mode == "live" and automatic:
        previous_calls = list(fake.calls)
        with pytest.raises(LoadError) as existing:
            workflows.execute(command, resource=RESOURCE, arguments={
                **args, "interval_s": 0.01, "input_control": "automatic",
                "confirm_input_on": True, "csv": str(path),
            })
        assert existing.value.code == "workflow_csv_exists"
        assert existing.value.details["workflow_execution_started"] is False and fake.calls == previous_calls


@pytest.mark.parametrize(("input_control", "fault"), [
    ("automatic", "queue_full"), ("maintain", "queue_full"), ("automatic", "stop_blocked"),
    ("automatic", "write_blocked"), ("maintain", "write_blocked"),
    ("automatic", "close_blocked"), ("automatic", "write"), ("automatic", "close"),
    ("automatic", "untrusted_and_close"), ("automatic", "off_failure_and_close"),
])
def test_powered_measurement_csv_failure_preserves_stop_and_cleanup(
        clock, monkeypatch, tmp_path, physical_measurement, input_control, fault):
    load = physical_measurement
    automatic = input_control == "automatic"
    load.input = not automatic
    entered, release = Event(), Event()
    if fault in {"untrusted_and_close", "off_failure_and_close"}:
        if fault == "off_failure_and_close":
            load.write_fail = "INP OFF"
        else:
            load.response_errors["MEAS:VOLT?"] = TimeoutError()
    blocked = fault in {"queue_full", "stop_blocked", "write_blocked", "close_blocked"}
    path = tmp_path / "samples.csv"
    real_open = workflow_csv.open_csv

    @contextmanager
    def open_file(target):
        with real_open(target) as output:
            class FaultyOutput:
                flush = output.flush

                def write(self, text):
                    if not text.startswith("sample_index"):
                        if fault == "write":
                            raise OSError("private device path")
                        if fault in {"queue_full", "stop_blocked", "write_blocked"}:
                            entered.set()
                            assert release.wait(5)
                    return output.write(text)

            yield FaultyOutput()
            if fault == "close_blocked":
                assert not load.input and load.calls[-2:] == ["INP OFF", "INP:STAT?"]
                entered.set()
                assert release.wait(5)
            elif fault in {"close", "untrusted_and_close", "off_failure_and_close"}:
                raise OSError("private device path")

    def progress(row):
        if fault == "queue_full" and row["sample_index"] == 2:
            assert entered.wait(3)
        if fault == "stop_blocked" and row["sample_index"] == 2:
            assert entered.wait(3)
            clock.set()
        if fault == "write_blocked":
            assert row["sample_index"] == 1, "Sampling continued while the only CSV write was blocked"

    if fault == "write_blocked":
        wait = clock.wait

        def wait_for_writer(timeout):
            if timeout > 0:
                assert entered.wait(3)
            return wait(timeout)

        monkeypatch.setattr(clock, "wait", wait_for_writer)
        monkeypatch.setattr(workflow_csv, "monotonic", lambda: clock.now)
    monkeypatch.setattr(workflow_csv, "open_csv", open_file)
    monkeypatch.setattr(workflow_csv.PoweredMeasurementCsv, "_capacity", 4)
    monkeypatch.setattr(workflow_csv.PoweredMeasurementCsv, "_wait_seconds", 0.5)
    args = {"interval_s": 0.01, "input_control": input_control, "confirm_input_on": automatic, "csv": str(path)}
    if fault in {"queue_full", "stop_blocked"}:
        command = "measure-log"
        args["manual_stop"] = True
    else:
        command = "measure-until"
        args.update(metric="voltage", operator="ge", threshold=12)
    if fault == "write_blocked":
        args.update(interval_s=30, threshold=13)
    try:
        with pytest.raises(LoadError) as failed:
            workflows.execute(command, resource=RESOURCE, stop=clock, on_sample=progress, arguments=args)
        error = failed.value
        details = error.details
        assert details["csv_incomplete"] and "csv_written" not in details
        assert "private" not in str(error)
        assert details["stop_reason"] != "condition_met"
        if fault in {"untrusted_and_close", "off_failure_and_close"}:
            assert error.code == "workflow_cleanup_unconfirmed"
            assert not details["cleanup"]["off_confirmed"] and details["manual_action_required"]
            assert details["csv_close_error"] == "OSError"
            if fault == "untrusted_and_close":
                assert details["original_error"]["code"] == "query_failed"
                assert "INP OFF" not in load.calls
            else:
                assert details["cleanup"]["error"]["code"] == "write_failed"
        elif automatic:
            assert details["cleanup"]["off_confirmed"] and not load.input
            assert load.calls[-2:] == ["INP OFF", "INP:STAT?"]
        else:
            assert load.input and all(call.endswith("?") for call in load.calls)
        if fault == "stop_blocked":
            assert error.code == "stopping" and details["stop_reason"] == "stopped"
        elif fault not in {"untrusted_and_close", "off_failure_and_close"}:
            assert error.code == "workflow_csv_failed"
        if blocked:
            assert entered.is_set() and details["csv_close_error"] == "TimeoutError"
            if fault == "queue_full":
                assert details["exception_type"] == "Full" and details["sample_count"] == 6
            if fault == "write_blocked":
                assert details["exception_type"] == "TimeoutError" and details["sample_count"] == 1
                assert 2 <= clock.now <= 2.1 and not clock.is_set()
            previous_calls = list(load.calls)
            for target in (path, tmp_path / "another.csv"):
                with pytest.raises(LoadError) as busy:
                    workflows.execute(command, resource=RESOURCE, arguments={**args, "csv": str(target)})
                assert busy.value.details["exception_type"] == "WriterBusy"
                assert busy.value.details["workflow_execution_started"] is False
            assert load.calls == previous_calls and not (tmp_path / "another.csv").exists()
    finally:
        release.set()
        # Wait for the injected I/O to exit before restoring its patches.
        assert workflow_csv.PoweredMeasurementCsv._active.acquire(timeout=3)
        workflow_csv.PoweredMeasurementCsv._active.release()


def test_discharge_stops_at_original_sample_limit_and_confirms_off(clock):
    load = RecordingLoad()
    result = run("cc-discharge", load, clock, interval_s=1, timeout_s=604801, current=0.5,
                 cutoff_voltage=3, confirm_input_on=True)
    assert result["stop_reason"] == "sample_limit_reached" and result["elapsed_s"] == 9999
    assert result["sample_count"] == 10_000 and result["last_measurement"]["voltage_v"] == 12
    assert load.io.count("MEAS:VOLT?") == 10_001  # Includes the initial Input-OFF reading.
    assert load.io[-2:] == ["INP OFF", "INP:STAT?"]
    assert result["input_state"] == "OFF" and result["cleanup"]["off_confirmed"] and not load.input_on


@pytest.mark.parametrize("values, size, ratio, timeout, reason, matched, count", [
    ([5, 5, 4], 3, 66, None, "condition_met", 2, 3),  # The last sample can miss.
    ([5, 5, 4, 5], 3, 67, None, "sample_limit_reached", 2, 4),  # Round up.
    ([4, 5, 4, 5], 3, 66, None, "condition_met", 2, 4),  # Condition wins at the sample limit.
    ([5, 4, 5, 5], 2, 100, None, "condition_met", 2, 4),
    ([5, 5], 3, 1, 2, "timeout", 2, 2),
])
def test_measure_until_evaluates_full_sliding_windows(clock, monkeypatch, values, size, ratio,
                                                     timeout, reason, matched, count):
    monkeypatch.setattr(workflows, "MAX_MEASUREMENT_SAMPLES", 4)
    load = RecordingLoad({"MEAS:VOLT?": list(map(str, values))})
    parameters = dict(interval_s=1, metric="voltage", operator="ge", threshold=5,
                      window_size=size, match_ratio=ratio)
    if timeout is None:
        result = run("measure-until", load, clock, **parameters)
    else:
        with pytest.raises(LoadError, match="time limit") as failed:
            run("measure-until", load, clock, timeout_s=timeout, **parameters)
        assert failed.value.code == "workflow_timeout"
        result = failed.value.details
    assert result["stop_reason"] == reason and result["sample_count"] == count
    assert result["condition_evaluation"] == {
        "window_size": size, "window_sample_count": min(count, size), "matched_sample_count": matched,
        "required_match_count": (size * ratio + 99) // 100, "match_ratio": ratio,
        "observed_match_ratio": 100 * matched / min(count, size),
    }


def test_measure_until_invalid_read_is_not_a_window_sample(clock):
    load = RecordingLoad({"MEAS:VOLT?": ["5", "malformed", "5"]})
    with pytest.raises(LoadError) as failed:
        run("measure-until", load, clock, interval_s=1, metric="voltage", operator="ge", threshold=5,
            window_size=2)
    assert failed.value.code == "invalid_response" and load.io.count("MEAS:VOLT?") == 2
    assert failed.value.details["sample_count"] == 1
    assert failed.value.details["condition_evaluation"]["window_sample_count"] == 1


@pytest.mark.parametrize("duration", [30, 604801, TIMEOUT_MAX * 2])
def test_cc_timed_load_checks_settings_then_waits_then_verifies_off(clock, duration):
    load = RecordingLoad()
    result = run("cc-timed-load", load, clock, current=0.5, duration_s=duration, confirm_input_on=True)
    assert result["stop_reason"] == "duration_elapsed" and result["elapsed_s"] == duration
    assert result["input_state"] == "OFF" and result["cleanup"]["off_confirmed"] and not load.input_on
    assert load.io.index("INP:STAT?") < load.io.index("CURR 0.5")
    assert load.io.index("CURR 0.5") < load.io.index("CURR?") < load.io.index("INP ON")
    assert load.io.index("INP ON") < load.io.index("INP OFF") < len(load.io) - 1
    assert result["sample_count"] == min(duration, 10_000)
    assert len(result["samples"]) == result["sample_count"]
    assert all(sample["current_a"] == 0.5 for sample in result["samples"])
    assert {"capacity_ah", "csv_written"}.isdisjoint(result)


@pytest.mark.parametrize("interrupt_at", ["initial", "between_samples"])
def test_standalone_interrupt_during_timed_wait_verifies_off(monkeypatch, clock, interrupt_at):
    load = RecordingLoad()
    waits = []

    def interrupt_wait(seconds):
        assert load.input_on
        waits.append(seconds)
        if seconds == 0 and interrupt_at == "between_samples":
            return
        raise KeyboardInterrupt

    # Keep standalone sleep (no stop Event), but use the deterministic clock
    # fixture. Immediate sampling first calls sleep(0); the next wait is 1 s.
    monkeypatch.setattr(workflows, "sleep", interrupt_wait)
    with pytest.raises(LoadError) as failed:
        workflows.execute("cc-timed-load", mode="simulate", simulator=load,
                          arguments={"current": 0.5, "duration_s": 30, "confirm_input_on": True})
    assert failed.value.code == "interrupted" and failed.value.details["stop_reason"] == "interrupted"
    assert failed.value.details["cleanup"]["off_confirmed"] and not load.input_on
    assert load.io[-2:] == ["INP OFF", "INP:STAT?"]
    assert waits == ([0] if interrupt_at == "initial" else [0, 1])
    samples = failed.value.details["samples"]
    assert len(samples) == failed.value.details["sample_count"] == (0 if interrupt_at == "initial" else 1)
    if samples:
        assert samples[0]["current_a"] == 0.5


@pytest.mark.parametrize("scenario", ["initial_on", "readback_mismatch", "csv_exists", "input_timer"])
def test_cc_preconditions_prevent_input_on(clock, tmp_path, scenario):
    load = RecordingLoad()
    arguments = dict(current=0.5, cutoff_voltage=3, timeout_s=20, confirm_input_on=True)
    code = scenario
    if scenario == "initial_on":
        load.input_on = True
        code = "input_not_off"
    elif scenario == "readback_mismatch":
        load.replies["CURR?"] = iter(["0"])
    elif scenario == "csv_exists":
        path = tmp_path / "existing.csv"
        path.write_text("original", encoding="utf-8")
        arguments["csv"] = str(path)
        code = "workflow_csv_exists"
    else:
        load.input_timer_enabled = True
        code = "input_timer_enabled"
    with pytest.raises(LoadError) as failed:
        run("cc-discharge", load, clock, **arguments)
    assert failed.value.code == code
    assert {"INP ON", "INP OFF"}.isdisjoint(load.io)
    if scenario == "initial_on":
        assert failed.value.details["input_state"] == "ON" and load.input_on
        assert all(command.endswith("?") for command in load.io)
    if scenario == "csv_exists":
        assert path.read_text(encoding="utf-8") == "original"
        assert failed.value.details["workflow_execution_started"] is False
        assert not load.io


def test_stop_during_cc_setup_prevents_input_on(clock):
    class StopAfterSetup(RecordingLoad):
        def query(self, command):
            reply = super().query(command)
            if command == "CURR?":
                clock.set()
            return reply

    load = StopAfterSetup()
    with pytest.raises(LoadError) as failed:
        run("cc-timed-load", load, clock, current=0.5, duration_s=30, confirm_input_on=True)
    assert failed.value.code == "stopping" and failed.value.exit_code == 3
    assert failed.value.details["input_state"] == "OFF"
    assert not failed.value.details["cleanup"]["attempted"]
    assert {"INP ON", "INP OFF"}.isdisjoint(load.io)


def test_cc_discharge_at_initial_cutoff_never_changes_input_or_configuration(clock):
    load = RecordingLoad()
    result = run("cc-discharge", load, clock, current=0.5, cutoff_voltage=12, timeout_s=2,
                 confirm_input_on=True)
    assert result["stop_reason"] == "voltage_cutoff" and result["initial_voltage_v"] == 12
    assert result["sample_count"] == result["capacity_ah"] == 0
    assert result["last_measurement"] is None and result["input_state"] == "OFF"
    assert result["cleanup"] == {"required": False, "attempted": False, "off_confirmed": True}
    assert not load.input_on and all(query.endswith("?") for query in load.io)


@pytest.mark.parametrize(
    ("voltage", "cutoff_ah", "timeout", "reason", "current_fails"),
    [
        ("3", None, 1.5, "voltage_cutoff", False),
        ("4", 0.0006, 4, "capacity_cutoff", False),
        ("3", 0.0006, 4, "voltage_cutoff", True),
        ("4", 0.0009, 2, "timeout", False),
    ],
)
def test_cc_discharge_cutoffs_use_measured_current_and_confirm_off(
    clock, voltage, cutoff_ah, timeout, reason, current_fails,
):
    class DelayedReading(RecordingLoad):
        def query(self, command):
            if command == "MEAS:CURR?" and command in self.io:
                clock.now += 0.25
                if current_fails:
                    raise OSError("No current reply after the voltage cutoff")
            if command == "FETC:POW?" and command in self.io:
                clock.now += 0.5
            return super().query(command)

    load = DelayedReading({"MEAS:VOLT?": ["12", "4", voltage], "MEAS:CURR?": ["1", "3"],
                           "FETC:POW?": ["4", "9.5"]})
    arguments = dict(current=0.5, cutoff_voltage=3, interval_s=1, timeout_s=timeout,
                     confirm_input_on=True)
    if cutoff_ah is not None:
        arguments["cutoff_capacity_ah"] = cutoff_ah
    if reason == "timeout":
        with pytest.raises(LoadError) as failed:
            run("cc-discharge", load, clock, **arguments)
        assert failed.value.code == "workflow_timeout"
        result = failed.value.details
    else:
        result = run("cc-discharge", load, clock, **arguments)
    expected = {"voltage_v": float(voltage)}
    if reason != "voltage_cutoff":
        expected["current_a"] = 3
    if reason == "timeout":
        expected["power_w"] = 9.5
    expected_capacity = 0 if reason == "voltage_cutoff" else (1 + 3) / 2 * 1.25 / 3600
    assert result["capacity_ah"] == pytest.approx(expected_capacity)
    assert result["stop_reason"] == reason and result["sample_count"] == 2
    assert result["last_measurement"] == expected
    assert result["elapsed_s"] == {"voltage_cutoff": 1, "capacity_cutoff": 1.25, "timeout": 2}[reason]
    assert result["cleanup"]["off_confirmed"] and not load.input_on
    assert load.io.count("INP OFF") == 1
    if reason != "timeout":
        assert load.io.count("FETC:POW?") == 1
    if reason == "voltage_cutoff":
        assert load.io.count("MEAS:CURR?") == 1


def test_cc_discharge_stops_when_capacity_exactly_reaches_cutoff(clock):
    load = RecordingLoad()
    result = run("cc-discharge", load, clock, current=0.4, cutoff_voltage=3,
                 cutoff_capacity_ah=0.001, timeout_s=9.5, confirm_input_on=True)
    assert result["stop_reason"] == "capacity_cutoff" and result["capacity_ah"] == 0.001
    assert result["sample_count"] == 10 and result["elapsed_s"] == 9
    assert result["cleanup"]["off_confirmed"] and not load.input_on


@pytest.mark.parametrize(("reason", "off_at", "close_failure"), [
    ("voltage_cutoff", 1, False), ("timeout", 1.5, False), ("stopped", 1, False),
    ("voltage_cutoff", 1, True), ("stopped", 1, True),
])
def test_discharge_finishes_off_cleanup_before_slow_csv_rows(clock, tmp_path, monkeypatch, reason, off_at, close_failure):
    class TimedLoad(RecordingLoad):
        def query(self, command):
            reply = super().query(command)
            if command == "FETC:POW?" and clock.now == 1 and reason == "stopped":
                clock.set()
            return reply

        def write(self, command):
            if command == "INP OFF":
                assert clock.now == off_at
            super().write(command)

    load = TimedLoad({"MEAS:VOLT?": ["12", "4", "3" if reason == "voltage_cutoff" else "4"]})
    original_write = csv.DictWriter.writerows

    def slow_write(writer, rows):
        for row in rows:
            assert not load.input_on and load.io[-1] == "INP:STAT?"
            clock.now += 2
        return original_write(writer, rows)

    monkeypatch.setattr(csv.DictWriter, "writerows", slow_write)
    path = tmp_path / "discharge.csv"
    arguments = dict(current=0.5, cutoff_voltage=3, timeout_s=1.5, confirm_input_on=True, csv=str(path))
    if close_failure:
        original_open = Path.open

        class FailingClose:
            def __init__(self, file):
                self.file = file

            def __getattr__(self, name):
                return getattr(self.file, name)

            def __enter__(self):
                self.file.__enter__()
                return self

            def __exit__(self, *exc):
                try:
                    self.file.__exit__(*exc)
                finally:
                    assert not load.input_on
                    raise OSError("CSV close failed")

        def open_with_failure(target, mode="r", *args, **kwargs):
            file = original_open(target, mode, *args, **kwargs)
            return FailingClose(file) if target == path and mode == "x" else file

        monkeypatch.setattr(Path, "open", open_with_failure)
    if reason == "voltage_cutoff" and not close_failure:
        result = run("cc-discharge", load, clock, **arguments)
        assert result["csv_written"]
    else:
        with pytest.raises(LoadError) as failed:
            run("cc-discharge", load, clock, **arguments)
        result = failed.value.details
        assert result["csv_incomplete"] and "csv_written" not in result
        if close_failure:
            assert failed.value.code == ("workflow_csv_failed" if reason == "voltage_cutoff" else "stopping")
            assert result["csv_close_error"] == "OSError"
        else:
            assert "csv_close_error" not in result
    assert result["stop_reason"] == reason and result["cleanup"]["off_confirmed"]
    assert result["input_state"] == "OFF" and not load.input_on
    assert result["elapsed_s"] == off_at + 4
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["sample_index"] for row in rows] == ["1", "2"]
    assert float(rows[0]["power_w"]) == 6
    if reason == "voltage_cutoff":
        assert rows[-1]["voltage_v"] == "3.0"
        assert rows[-1]["current_a"] == rows[-1]["power_w"] == ""
    else:
        assert float(rows[-1]["power_w"]) == result["last_measurement"]["power_w"]


@pytest.fixture
def csv_fault(monkeypatch):
    original_open = Path.open

    def inject(path, *, header=False, row=False, close=False):
        class FaultyFile:
            def __init__(self, file):
                self.file = file

            def __enter__(self):
                self.file.__enter__()
                return self

            def __exit__(self, *exc):
                self.file.__exit__(*exc)
                if close:
                    raise OSError("CSV close failed")

            def write(self, text):
                if row and not text.startswith("sample_index"):
                    raise csv.Error("CSV row write failed")
                return self.file.write(text)

            def flush(self):
                if header:
                    raise OSError("CSV header flush failed")
                return self.file.flush()

        def open_with_fault(target, mode="r", *args, **kwargs):
            file = original_open(target, mode, *args, **kwargs)
            return FaultyFile(file) if target == path and mode == "x" else file

        monkeypatch.setattr(Path, "open", open_with_fault)

    return inject


@pytest.mark.parametrize("scenario", [
    "untrusted", "off_unconfirmed", "csv_write_failed", "csv_write_close_failed",
    "header_flush_failed", "header_flush_close_failed",
])
def test_discharge_failure_reports_safe_state_and_retains_csv(clock, tmp_path, monkeypatch, csv_fault, scenario):
    class FaultyLoad(RecordingLoad):
        def write(self, command):
            if command == "INP OFF" and scenario == "off_unconfirmed":
                self.io.append(command)
                return
            super().write(command)

    def fail_write(self, rows):
        assert scenario in {"csv_write_failed", "csv_write_close_failed"}, "Skip row export when OFF is unconfirmed"
        assert rows
        raise OSError("Unwritable file")

    monkeypatch.setattr(csv.DictWriter, "writerows", fail_write)

    voltage = OSError("No reply") if scenario == "untrusted" else "3"
    load = FaultyLoad({"MEAS:VOLT?": ["12", "4", voltage]})
    path = tmp_path / "fault.csv"
    header_failure = scenario.startswith("header_flush")
    close_failure = scenario.endswith("_close_failed")
    if header_failure or close_failure:
        csv_fault(path, header=header_failure, close=close_failure)
    with pytest.raises(LoadError) as failed:
        run("cc-discharge", load, clock, current=0.5, cutoff_voltage=3, timeout_s=2,
            confirm_input_on=True, csv=str(path))
    error = failed.value
    assert path.is_file() and error.details["csv_incomplete"] is True
    assert error.details.get("csv_close_error") == ("OSError" if close_failure else None)
    if header_failure:
        assert error.code == "workflow_csv_failed"
        assert error.details["workflow_execution_started"] is False
        assert error.details["sample_count"] == 0 and not load.io and not load.input_on
    elif scenario in {"csv_write_failed", "csv_write_close_failed"}:
        assert error.code == "workflow_csv_failed"
        assert error.details["input_state"] == "OFF"
        assert error.details["cleanup"]["off_confirmed"] and not load.input_on
    else:
        assert error.code == "workflow_cleanup_unconfirmed"
        assert error.details["manual_action_required"] is True
        assert error.details["input_state"] == "UNKNOWN" and load.input_on
        assert error.details["sample_count"] >= 1
        with path.open(encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            assert reader.fieldnames and list(reader) == []
        if scenario == "untrusted":
            assert error.details["original_error"]["code"] == "query_failed"
            assert load.io[-1] == "MEAS:VOLT?" and "INP OFF" not in load.io
        else:
            assert error.details["cleanup"]["error"]["code"] == "input_off_not_confirmed"
            assert load.io.count("INP OFF") == 1


@pytest.mark.parametrize("scenario", ["stop", "write_failed", "write_close_failed"])
def test_measure_stop_keeps_partial_results_and_does_not_write_input(clock, tmp_path, csv_fault, scenario):
    class StopAfterSample(RecordingLoad):
        def query(self, command):
            reply = super().query(command)
            if command == "FETC:POW?" and scenario == "stop":
                clock.set()
            return reply

    load = StopAfterSample()
    load.input_on = True
    path = tmp_path / "partial.csv"
    if scenario != "stop":
        csv_fault(path, row=True, close=scenario == "write_close_failed")
    with pytest.raises(LoadError) as failed:
        run("measure-log", load, clock, interval_s=1, manual_stop=True, csv=str(path))
    error = failed.value
    assert error.details["sample_count"] == error.details["retained_sample_count"] == 1
    assert error.details["samples_truncated"] is False
    assert error.details["last_measurement"] is not None
    assert error.details["csv_incomplete"] and load.input_on
    assert all(command.endswith("?") for command in load.io)
    if scenario == "stop":
        assert error.code == "stopping" and error.details["stop_reason"] == "stopped"
        assert "csv_close_error" not in error.details
    else:
        assert error.code == "workflow_csv_failed" and error.details["stop_reason"] == "error"
        assert error.details["exception_type"] == "Error"
        assert error.details.get("csv_close_error") == ("OSError" if scenario == "write_close_failed" else None)
        assert "workflow_execution_started" not in error.details
    with path.open(encoding="utf-8", newline="") as file:
        assert len(list(csv.DictReader(file))) == (1 if scenario == "stop" else 0)


@pytest.mark.parametrize(
    ("command", "flags"),
    [
        ("measure-log", ["--interval-s", ".001", "--count", "1"]),
        ("measure-log", ["--interval-s", "1", "--duration-s", ".01"]),
        ("measure-until", ["--interval-s", ".01", "--metric", "voltage",
                           "--operator", "ge", "--threshold", "12", "--timeout-s", "1"]),
        ("cc-timed-load", ["--current", ".5", "--duration-s", ".001", "--confirm"]),
        ("cc-discharge", ["--current", ".5", "--cutoff-voltage", "12", "--timeout-s", "1",
                          "--confirm"]),
    ],
)
def test_cli_workflows_use_json_with_simulator_and_refuse_live(command, flags, capsys):
    assert main([command, *flags, "--simulate"]) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["ok"] and outcome["command"] == command
    assert main([command, *flags]) == 2
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["error"]["code"] == "missing_resource"

@pytest.mark.parametrize("command,options,count,stop_reason", [
    ("measure-log", ["--count", "2"], 2, "completed"),
    ("measure-until", ["--metric", "voltage", "--operator", "ge", "--threshold", "12",
                       "--timeout-s", "1"], 1, "condition_met"),
])
@pytest.mark.parametrize("contributor", [False, True])
def test_workflow_cli_uses_one_readonly_visa_session(fake_visa, capsys, command, options,
                                                     count, stop_reason, contributor):
    args = [command, "--resource", "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR",
            *(["--hardware-validation", "workflow"] if contributor else []), "--interval-s", ".001", *options]
    if contributor:
        assert main([*args, "--simulate"]) == 2
        assert not fake_visa.calls
        capsys.readouterr()
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "input_not_off"
    assert [call for call in fake_visa.calls if isinstance(call, str) and call.endswith("?")] == [
        "*IDN?", "INP:STAT?",
    ]
    assert fake_visa.calls.count("open_resource") == fake_visa.calls.count("session_close") == 1

    fake_visa.calls.clear()
    assert main([*args, "--input-control", "maintain"]) == 0
    maintained = json.loads(capsys.readouterr().out)["result"]
    assert maintained["input_state"] == "ON" and len(maintained["samples"]) == count
    assert "INP ON" not in fake_visa.calls and "INP OFF" not in fake_visa.calls
    fake_visa.calls.clear()
    fake_visa.responses["INP:STAT?"] = "0"
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result.get("validation_only", False) is contributor
    assert result["sample_count"] == count and result["input_state"] == "OFF"
    assert result["stop_reason"] == stop_reason and result["last_measurement"]["voltage_v"] == 12.0
    assert fake_visa.calls.count("*IDN?") == 1
    assert fake_visa.calls.index("*IDN?") < fake_visa.calls.index("INP:STAT?") < fake_visa.calls.index("MEAS:VOLT?")
    assert fake_visa.calls.count("MEAS:VOLT?") == count
    assert fake_visa.calls.count("open_resource") == fake_visa.calls.count("session_close") == 1


@pytest.mark.parametrize("scenario", ["timed", "timed_latency", "timed_fractional_clock", "early_wake", "early_drop", "late_drop",
                                       "sample_gap", "capacity", "stop", "lost", "late_off", "late_off_reply",
                                       "late_on_reply", "late_off_budget_reply", "voltage",
                                       "discharge_drop", "discharge_input_off", "product_timed", "product_capacity",
                                       "product_lost", "product_cr_origin", "product_voltage", "product_full_latency",
                                       "product_automatic_log", "product_automatic_until",
                                       "product_automatic_deadline", "automatic_deadline",
                                       "full_latency", "full_no_budget", "full_lost",
                                       "automatic_log", "automatic_until", "automatic_stop",
                                       "automatic_timeout", "automatic_lost", "automatic_late_off",
                                       "maintain_log", "maintain_until"])
def test_contributor_cc_owns_bounded_on_and_cleanup(clock, monkeypatch, capsys, tmp_path, scenario):
    product = scenario.startswith("product_")
    scenario = scenario.removeprefix("product_")
    maintain = scenario.startswith("maintain_")
    automatic = scenario.startswith("automatic_") or maintain
    full = scenario.startswith("full_")
    csv_requested = full or scenario == "capacity" or maintain or (
        not product and scenario in {"automatic_log", "automatic_until"})
    current = 0.2 if product else 0.1
    duration = 12 if product else 5

    class PhysicalLoad(ValidationFake):
        query_delay = 0.25 if scenario == "full_no_budget" else 0.15

        def write(self, command):
            if command == "INP OFF":
                self.loaded_before_off = self.input
            super().write(command)
            if command == "INP ON":
                self.dispatched = clock.now
                assert self.timeout <= 500
                clock.now += 1.25  # Time spent in the SCPI ON write counts against loading time.
                if scenario in {"stop", "automatic_stop"}:
                    clock.set()
            if command == "INP OFF":
                self.off_at = clock.now
                if scenario in {"late_off", "automatic_late_off"}:
                    clock.now = self.dispatched + 10.01  # Native backend did not meet the configured timeout.
                if scenario == "late_off_budget_reply":
                    clock.now = self.dispatched + 9.0

        def query(self, command):
            if command == "MEAS:VOLT?" and scenario == "automatic_deadline" and self.input:
                response = super().query(command)
                clock.now = self.dispatched + 4.99
                return response
            if command == "MEAS:VOLT?" and scenario == "full_lost" and self.input:
                self.calls.append(command)
                raise TimeoutError()
            if (scenario in {"timed_latency", "timed_fractional_clock", "late_drop", "sample_gap",
                             "full_latency", "full_no_budget"}
                    and hasattr(self, "dispatched")):
                # Return the value sampled at query start; the reply takes
                # the real configured delay even if Input drops in between.
                response = super().query(command)
                delay = 0.45 if scenario == "sample_gap" and clock.now - self.dispatched > 2 else self.query_delay
                clock.wait(delay)
                return response
            if (command == "INP:STAT?"
                    and scenario in {"late_off_reply", "late_on_reply", "late_off_budget_reply"}
                    and hasattr(self, "off_at")):
                response = super().query(command)
                clock.now = self.dispatched + 10.01
                return "1" if scenario == "late_on_reply" else response
            if command == "MEAS:CURR?" and scenario in {"lost", "automatic_lost"}:
                self.calls.append(command)
                raise TimeoutError()
            if command == "MEAS:CURR?" and self.input:
                if scenario == "discharge_drop":
                    self.calls.append(command)
                    return "0"
                if scenario == "discharge_input_off" and self.calls.count(command) == 1:
                    self.input = False
                    self.calls.append(command)
                    return "0.1"
            if command == "MEAS:VOLT?" and scenario == "voltage" and self.input:
                self.calls.append(command)
                return "4.4"
            return super().query(command)

    fake = PhysicalLoad()
    fake.range = 6
    if automatic:
        fake.current = current
    if scenario == "cr_origin":
        fake.function = "RES"
    fake.values.update({"INP:TIM": "0", "MEAS:VOLT": "5", "MEAS:CURR": str(current),
                        "FETC:POW": str(5 * current)})
    opened = []

    @contextmanager
    def open_fake(resource, *, query_delay_s):
        opened.append(resource)
        yield fake, {}

    monkeypatch.setattr(workflows, "open_session", open_fake)
    if scenario == "early_wake":
        wait = clock.wait

        def wake_early(timeout):
            return wait(timeout - 0.0005 if timeout > 1 else timeout)

        monkeypatch.setattr(clock, "wait", wake_early)
    if scenario in {"early_drop", "late_drop"}:
        wait = clock.wait
        drop_at = 2 if scenario == "early_drop" else 4.9

        def drop_early(timeout):
            if fake.input and clock.now < fake.dispatched + drop_at <= clock.now + timeout:
                fake.input = False
            return wait(timeout)

        monkeypatch.setattr(clock, "wait", drop_early)
    clock.now = 10.000000123 if scenario == "timed_fractional_clock" else 10
    reported_start = []
    discharge = scenario in {"capacity", "voltage", "discharge_drop", "discharge_input_off"}
    command = "cc-discharge" if discharge else "cc-timed-load"
    settings = (["--cutoff-voltage", "4.5", "--cutoff-capacity-ah", "0.00010", "--interval-s", "0.5",
                 "--timeout-s", "6"] if discharge else ["--duration-s", str(duration)])
    settings = ["--current", str(current), *settings]
    csv_path = tmp_path / "physical.csv"
    if full:
        settings += ["--interval-s", "2" if product else "1"]
    if automatic:
        command = ("measure-log" if scenario in {"automatic_log", "maintain_log", "automatic_deadline"}
                   else "measure-until")
        settings = ["--input-control", "maintain" if maintain else "automatic", "--interval-s",
                    "11" if product and scenario == "automatic_log" else "0.5"]
        settings += (["--duration-s", "5"] if scenario == "automatic_deadline" else
                     ["--count", "2"] if command == "measure-log" else
                     ["--metric", "current", "--operator", "ge", "--threshold",
                      "0.2" if scenario in {"automatic_stop", "automatic_timeout"} else
                      "0.19" if product else "0.09", "--timeout-s", "4" if product else "2"])
    if scenario == "automatic_until" and not product:
        settings[settings.index("--timeout-s") + 1] = "5"
        settings += ["--window-size", "3", "--match-ratio", "100"]
    if csv_requested:
        settings += ["--csv", str(csv_path)]
    args = [command, "--resource", RESOURCE, *([] if product else ["--hardware-validation", "workflow"]),
            *settings, "--json"]
    run = maintain_main if maintain else main
    assert run(args) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "confirmation_required"
    assert not opened
    status = run([*args, "--confirm"], contributor_stop=clock, workflow_on_write_started=reported_start.append)
    outcome = json.loads(capsys.readouterr().out)
    assert opened == [RESOURCE]
    if scenario == "cr_origin":
        assert status == 2 and outcome["error"]["code"] == "unsupported_live_scope"
        assert not reported_start and all("?" in call for call in fake.calls)
        return
    assert reported_start == [int(fake.dispatched * 10**9)]
    assert fake.calls.count("INP ON") == 1
    if automatic:
        assert all(call in {"SYST:REM", "INP ON", "INP OFF"} or call.endswith("?") for call in fake.calls)
    if scenario in {"lost", "automatic_lost", "full_lost"}:
        assert status == 3 and outcome["error"]["details"]["manual_action_required"]
        assert "INP OFF" not in fake.calls
        assert fake.calls[-1] == ("MEAS:VOLT?" if full else "MEAS:CURR?")
        if full:
            assert len(csv_path.read_text(encoding="utf-8").splitlines()) == 1
        return
    assert fake.calls.count("INP OFF") == 1
    if scenario in {"late_off", "late_off_reply", "late_on_reply", "late_off_budget_reply", "automatic_late_off"}:
        assert status == 3 and outcome["error"]["code"] == "workflow_cleanup_unconfirmed"
        details = outcome["error"]["details"]
        assert details["manual_action_required"] and not details["cleanup"]["off_confirmed"]
        assert details["input_state"] == "UNKNOWN"
        assert details["off_write_started_ns"] >= details["on_write_started_ns"]
        assert "off_confirmed_ns" not in details
        if scenario in {"late_off_reply", "late_off_budget_reply"}:
            assert details["off_reply_received_ns"] - details["on_write_started_ns"] > 10**10
            expected = "workflow_timeout" if scenario == "late_off_budget_reply" else "input_off_not_confirmed"
            assert details["cleanup"]["error"]["code"] == expected
        else:
            assert "off_reply_received_ns" not in details
        return
    assert not fake.input
    if scenario == "automatic_deadline":
        assert status == 3 and outcome["error"]["code"] == "workflow_timeout"
        assert outcome["error"]["details"]["cleanup"]["off_confirmed"]
        assert fake.calls.count("MEAS:VOLT?") == 1
        assert "MEAS:CURR?" not in fake.calls and "FETC:POW?" not in fake.calls
        return
    if scenario in {"automatic_stop", "automatic_timeout", "full_no_budget"}:
        assert status == 3
        error = outcome["error"]
        assert error["code"] == {"automatic_stop": "stopping", "automatic_timeout": "workflow_timeout",
                                 "full_no_budget": "workflow_load_unconfirmed"}[scenario]
        details = error["details"]
        assert details["cleanup"]["off_confirmed"]
        assert details["off_confirmed_ns"] - details["on_write_started_ns"] <= 10**10
        if full:
            assert details["samples"] == [] and details["current_samples"]
            assert details["off_write_started_ns"] - details["on_write_started_ns"] == 5 * 10**9
        elif scenario == "automatic_timeout":
            assert details["samples"] and details["sample_count"] == len(details["samples"])
        return
    if scenario in {"discharge_drop", "discharge_input_off"}:
        assert status == 3 and outcome["error"]["code"] == "workflow_load_unconfirmed"
        details = outcome["error"]["details"]
        expected = {"voltage_v": 5, "current_a": 0}
        if scenario == "discharge_input_off":
            expected.update(current_a=0.1, input_state="OFF")
        assert details["failed_measurement"] == expected
        assert details["sample_count"] == (1 if scenario == "discharge_input_off" else 0)
        assert details["capacity_ah"] == 0 and details["cleanup"]["off_confirmed"]
        assert details["off_confirmed_ns"] - details["on_write_started_ns"] <= 10**10
        return
    if (scenario in {"stop", "early_drop", "sample_gap"} or (scenario == "voltage" and not product)
            or (scenario == "late_drop" and status != 0)):
        assert status == 3
        error = outcome["error"]
        expected = {"stop": "stopping", "voltage": "capacity_cutoff_unconfirmed",
                    "early_drop": "workflow_load_unconfirmed", "late_drop": "workflow_load_unconfirmed",
                    "sample_gap": "workflow_load_unconfirmed"}
        assert error["code"] == expected[scenario]
        assert error["details"]["cleanup"]["off_confirmed"]
        return
    assert status == 0
    result = outcome["result"]
    assert result["input_state"] == "OFF" and result["cleanup"]["off_confirmed"]
    elapsed_on = result["off_confirmed_ns"] - result["on_write_started_ns"]
    if not product:
        assert elapsed_on <= 10**10
    elif not discharge and (not automatic or command == "measure-log"):
        assert elapsed_on > 10**10
    if csv_requested:
        with csv_path.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        assert result["csv_written"] and len(rows) == result["sample_count"] == len(result["samples"])
        assert result["samples"] == [{key: float(value) for key, value in row.items() if value != ""}
                                     for row in rows]
    if automatic:
        assert result["input_control"] == ("maintain" if maintain else "automatic")
        if maintain:
            assert result["maintain_evidence"] == {"initial_input_state": "ON", "final_input_state": "ON"}
            on, off = fake.calls.index("INP ON"), fake.calls.index("INP OFF")
            assert all(call.endswith("?") or call == "SYST:REM" for call in fake.calls[on + 1:off])
        assert result["stop_reason"] == ("completed" if command == "measure-log" else "condition_met")
        expected_count = 2 if command == "measure-log" else 3 if "--window-size" in settings else 1
        assert result["sample_count"] == result["retained_sample_count"] == len(result["samples"]) == expected_count
        assert not result["samples_truncated"]
        if command == "measure-until":
            assert result["condition_evaluation"]["matched_sample_count"] == expected_count
        assert all(row["current_a"] == current for row in result["samples"])
        return
    if csv_requested:
        if full:
            assert all({"voltage_v", "current_a", "power_w"} <= row.keys() for row in result["samples"])
        else:
            assert rows[-1]["power_w"] == "" and rows[-1]["current_a"] != "" and rows[-1]["voltage_v"] != ""
    if not discharge:
        if scenario != "late_drop":
            assert fake.loaded_before_off
        assert duration * 10**9 <= result["off_write_started_ns"] - result["on_write_started_ns"] <= duration * 10**9 + 1
        # The bounded functional verdict does not imply continuous loading.
        assert result["load_duration_confirmed"] is True
        assert result["load_evidence_resolution_ns"] == 10**9
        assert result["load_evidence_tail_ns"] == (
            result["off_write_started_ns"] - result["current_samples"][-1]["sample_started_ns"])
        assert 0 <= result["load_evidence_tail_ns"] <= 10**9
        assert result["load_evidence_source"] == "instrument_current_samples"
        assert len(result["current_samples"]) >= 2
        assert result["current_samples"][-1]["sample_completed_ns"] <= result["off_write_started_ns"]
        assert all(sample["input_state"] == "ON" and sample["current_a"] == current
                   for sample in result["current_samples"])
    elif scenario == "voltage":
        assert result["stop_reason"] == "voltage_cutoff"
        assert result["last_measurement"]["voltage_v"] == 4.4
    else:
        assert result["stop_reason"] == "capacity_cutoff" and result["capacity_ah"] >= 0.00010


@pytest.mark.parametrize("flags", [[], ["--count", "1", "--duration-s", "1"],
                                   ["--manual-stop", "--count", "1"]])
def test_cli_measure_log_requires_one_stop_option(flags, capsys):
    assert main(["measure-log", "--dry-run", "--interval-s", "1", *flags]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "argument_error"


def test_dry_run_previews_without_simulator_io_or_csv_creation(capsys, tmp_path, monkeypatch):
    def no_simulator():
        pytest.fail("dry-run must not create a simulator")

    monkeypatch.setattr(workflows, "ControlSimulator", no_simulator)
    path = tmp_path / "new-directory" / "discharge.csv"
    assert main(["cc-discharge", "--dry-run", "--current", ".5000", "--cutoff-voltage", "3",
                 "--timeout-s", "604801", "--csv", str(path)]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert plan["hardware_access"] is False and plan["csv_requested"] is True
    assert plan["input_on_requires_confirmation"] is True
    assert plan["arguments"]["current"] == "0.5000" and plan["arguments"]["range"] == "low"
    assert plan["arguments"]["timeout_s"] == "604801"
    assert str(path) not in json.dumps(plan) and not path.parent.exists()
    assert main(["measure-log", "--dry-run", "--interval-s", "1", "--manual-stop", "--csv", str(path)]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert plan["arguments"] == {"interval_s": "1", "manual_stop": True}
    assert plan["measurement"]["max_samples"] == 1_000_000
    assert plan["measurement"]["max_retained_samples"] == 10_000 and not path.parent.exists()
    assert main(["measure-log", "--dry-run", "--interval-s", "1", "--count", "1000000"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["arguments"]["count"] == 1_000_000
    assert main(["measure-log", "--dry-run", "--interval-s", "1", "--count", "1000000",
                 "--input-control", "automatic", "--csv", str(path)]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert plan["arguments"]["count"] == 1_000_000 and plan["csv_requested"]
    assert plan["measurement"]["live_input_on"] == {"requires_end": False, "csv_input_controls": ["automatic", "maintain"]}
    assert not path.parent.exists()
    assert main(["measure-until", "--dry-run", "--interval-s", "1", "--metric", "voltage",
                 "--operator", "ge", "--threshold", "4.2", "--window-size", "3", "--match-ratio", "80"]) == 0
    plan = json.loads(capsys.readouterr().out)["result"]
    assert plan["arguments"]["window_size"] == 3 and plan["arguments"]["match_ratio"] == 80
    assert "timeout_s" not in plan["arguments"]


@pytest.mark.parametrize(
    ("command", "arguments", "code"),
    [
        ("measure-log", {"interval_s": 1, "count": True}, "argument_error"),
        ("measure-log", {"interval_s": 1, "count": 1_000_001}, "argument_error"),
        ("measure-log", {"interval_s": 1, "manual_stop": 1}, "argument_error"),
        ("measure-until", {"interval_s": 1, "metric": "voltage", "operator": "ge",
                           "threshold": 4.5, "window_size": 1001}, "argument_error"),
        ("measure-until", {"interval_s": 1, "metric": "voltage", "operator": "ge",
                           "threshold": 4.5, "match_ratio": 0}, "argument_error"),
        ("measure-until", {"interval_s": 1, "metric": "voltage", "operator": "ge",
                           "threshold": 4.5, "match_ratio": 99.5}, "argument_error"),
        ("measure-log", {"interval_s": 0.0009, "count": 1}, "argument_error"),
        ("measure-log", {"interval_s": 3600.001, "count": 1}, "argument_error"),
        ("measure-log", {"interval_s": 1, "duration_s": 0}, "argument_error"),
        ("measure-until", {"interval_s": 0.001, "metric": "power", "operator": "gt",
                           "timeout_s": -1, "threshold": 0}, "argument_error"),
        ("cc-timed-load", {"current": 0.5, "duration_s": float("inf")}, "argument_error"),
        ("cc-timed-load", {"current": 0.5, "duration_s": 1, "csv": "timed.csv"}, "confirmation_required"),
        ("cc-timed-load", {"current": 0.5, "duration_s": 1}, "confirmation_required"),
        ("cc-discharge", {"current": 0.5, "timeout_s": 5}, "argument_error"),
        ("cc-discharge", {"current": 0.5, "timeout_s": float("nan"), "cutoff_voltage": 3}, "argument_error"),
        ("cc-discharge", {"current": 0.5, "cutoff_voltage": 3, "cutoff_capacity_ah": 0,
                          "timeout_s": 5}, "argument_error"),
    ],
)
def test_invalid_requests_fail_before_simulation(command, arguments, code, clock):
    load = RecordingLoad()
    with pytest.raises(LoadError) as failed:
        run(command, load, clock, **arguments)
    assert failed.value.code == code and not load.io


@pytest.mark.parametrize("command, settings", [
    ("measure-log", {"count": 2}),
    ("measure-until", {"metric": "current", "operator": "ge", "threshold": 0.1, "timeout_s": 2}),
])
def test_measurement_automatic_uses_existing_setpoint_and_confirms_off(clock, command, settings):
    load = RecordingLoad()
    load.current_a = 0.5
    result = run(command, load, clock, interval_s=0.5, input_control="automatic",
                 confirm_input_on=True, **settings)
    assert result["input_state"] == "OFF" and result["cleanup"]["off_confirmed"]
    assert result["samples"] and all(row["current_a"] == 0.5 for row in result["samples"])
    assert not any(item.startswith(("CURR ", "FUNC ", "CURR:RANG ")) for item in load.io)
    assert load.io.count("INP ON") == load.io.count("INP OFF") == 1


def test_simulated_timed_load_csv_matches_samples(clock, tmp_path):
    path = tmp_path / "timed.csv"
    result = run("cc-timed-load", RecordingLoad(), clock, current=0.5, duration_s=2,
                 interval_s=0.5, confirm_input_on=True, csv=str(path))
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == result["sample_count"] == 4
    assert result["samples"] == [{key: float(value) for key, value in row.items()} for row in rows]
    assert result["cleanup"]["off_confirmed"]


def test_workflow_text_output_without_csv(capsys):
    assert main(["measure-log", "--simulate", "--interval-s", "0.001", "--count", "1", "--text"]) == 0
    output = capsys.readouterr().out
    assert "sample_index" in output and "voltage_v" in output and "sample_count" in output
    assert output.count("sample_index") == 1


def test_workflow_completes_csv_with_blocked_text_output(tmp_path):
    path = tmp_path / "measurements.csv"
    count = 25_000
    # Use a simulated clock and deliberately leave the child's stdout pipe unread until exit.
    code = """
from electronicload_tool_cli.cli import main
from electronicload_tool_core import workflows
now = 0.0
def advance(seconds):
    global now
    now += seconds
workflows.monotonic = lambda: now
workflows.sleep = advance
raise SystemExit(main())
"""
    with subprocess.Popen([sys.executable, "-c", code, "measure-log", "--simulate", "--text",
                           "--interval-s", "0.001", "--count", str(count), "--csv", str(path)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            assert process.wait(timeout=20) == 0
        finally:
            if process.poll() is None:
                process.kill()
            stdout, stderr = process.communicate()
    assert "sample_index" in stdout
    assert "terminal output is incomplete" in stderr
    assert f"sample_count: {count}" in stderr
    with path.open(encoding="utf-8", newline="") as file:
        assert [int(row["sample_index"]) for row in csv.DictReader(file)] == list(range(1, count + 1))


def test_workflow_sample_callback_matches_final_result(clock):
    rows = []
    result = workflows.execute("measure-log", mode="simulate",
                               arguments={"interval_s": 0.5, "count": 2},
                               stop=clock, on_sample=rows.append)
    assert rows == result["samples"] and len(rows) == 2
