"""Single slot, snapshots, bounded history, and cooperative shutdown."""

import csv
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep

import pytest

from electronicload_tool_core.errors import LoadError
from electronicload_tool_webui import commands
from electronicload_tool_webui.jobs import JobManager, RequestError, ShutdownIncomplete


@pytest.fixture
def manager():
    instance = JobManager()
    yield instance
    # Tests may deliberately leave TRACE recovery unresolved. Dispose the
    # offline test executor without treating that as a successful Quit.
    instance.shutdown_for_exit()


def context(manager, mode):
    return manager.update_context({"mode": mode,
                                   "context_generation": manager.context()["context_generation"]})


def submit(manager, current, command="measure"):
    return manager.submit({"command": command, "parameters": {}, "runtime": {
        "mode": current["mode"], "backend": "system",
        "planning_model_id": current["planning_model_id"],
        "context_generation": current["context_generation"]}})


def finish(manager, job_id):
    deadline = monotonic() + 3
    while monotonic() < deadline:
        job = manager.get(job_id)
        if job["status"] in {"completed", "failed", "cancelled"}:
            return job
        sleep(0.002)
    pytest.fail("Job did not finish.")


@pytest.mark.parametrize("cleanup_failed", [False, True])
def test_atomic_admission_context_and_shutdown(manager, monkeypatch, cleanup_failed):
    entered, release = Event(), Event()
    old = context(manager, "simulate")

    def execute(command, snapshot, simulator):
        entered.set()
        assert release.wait(3)
        if cleanup_failed:
            raise LoadError("cleanup_failed", "VISA cleanup failed.", 3,
                            cleanup_errors=[{"code": "cleanup_failed", "message": "Could not close session."}])
        return {"mode": snapshot["mode"]}

    monkeypatch.setattr(commands, "execute", execute)

    def attempt():
        try:
            return submit(manager, old)
        except RequestError as exc:
            return exc.status

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(lambda _: attempt(), range(2)))
        assert entered.wait(1)
        assert sum(isinstance(value, dict) for value in outcomes) == 1
        assert 409 in outcomes
        job_id = next(value["job_id"] for value in outcomes if isinstance(value, dict))
        new = context(manager, "dry-run")
        manager.clear()
        assert len(manager.history()) == 1
        assert not manager.shutdown(timeout=0.01)
        with pytest.raises(RequestError) as exc:
            submit(manager, new)
        assert exc.value.status == 503
    finally:
        release.set()
    result = finish(manager, job_id)
    assert result["context"] == old
    assert manager.context() == new
    if cleanup_failed:
        assert result["status"] == "failed" and result["error"]["code"] == "cleanup_failed"
        manager.clear()
        with pytest.raises(ShutdownIncomplete, match="VISA cleanup failed"):
            manager.shutdown()
    else:
        assert result["result"]["mode"] == "simulate"
    assert manager.shutdown()


def test_history_limit_clear_and_error(manager, monkeypatch):
    current = context(manager, "simulate")
    monkeypatch.setattr(commands, "execute", lambda *args: {"value": 1})
    ids = [finish(manager, submit(manager, current)["job_id"])["job_id"] for _ in range(101)]
    assert len(manager.history()) == 100
    with pytest.raises(RequestError) as exc:
        manager.get(ids[0])
    assert exc.value.status == 404

    def error(*args):
        raise LoadError("test_error", "Test error", partial={"value": 1})

    monkeypatch.setattr(commands, "execute", error)
    failure = finish(manager, submit(manager, current)["job_id"])
    assert failure["status"] == "failed"
    assert failure["error"]["details"]["partial"] == {"value": 1}
    manager.clear()
    assert manager.history() == []


def wait_snapshot(manager, predicate, timeout=5):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        value = manager.monitor_snapshot()
        if predicate(value):
            return value
        sleep(0.002)
    pytest.fail("Monitor state did not arrive.")


def test_monitor_yields_io_to_foreground_and_stops_cooperatively(manager, monkeypatch, tmp_path):
    current = context(manager, "simulate")
    reading, release_read, foreground, release_job = Event(), Event(), Event(), Event()
    writing, release_write = Event(), Event()
    calls = []
    writer = csv.DictWriter

    class DelayedWriter(writer):
        def writerow(self, row):
            if row.get("sequence") == 1:
                writing.set()
                assert release_write.wait(3)
            return super().writerow(row)

    monkeypatch.setattr(csv, "DictWriter", DelayedWriter)

    def execute(command, snapshot, simulator):
        calls.append(command)
        if command == "measure":
            reading.set()
            assert release_read.wait(3)
            return {"voltage_v": 5.0, "current_a": 0.1, "power_w": 0.4}
        if command == "identify":
            foreground.set()
            assert release_job.wait(3)
            return {"model": "test"}
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    payload = {"context_generation": current["context_generation"]}
    target = tmp_path / "monitor.csv"
    monitor = manager.start_monitor({**payload, "csv_output": {
        "pc_output_dir": str(tmp_path), "filename": target.name}})
    try:
        assert reading.wait(1)
        job = submit(manager, current, "identify")
        assert manager.monitor_snapshot()["status"] == "busy"
        assert not foreground.is_set()
        release_read.set()
        assert writing.wait(2)
        assert foreground.wait(2)  # The CSV write is still blocked.
        assert calls == ["measure", "input-state", "identify"]
        sample = manager.monitor_snapshot()["samples"][-1]
        assert sample["power_w"] == 0.4  # Core's actual value, not V × I.
        manager.stop_monitor({**payload, "monitor_id": monitor["monitor_id"]})
        assert manager.monitor_snapshot()["active"]
        release_write.set()
        stopped = wait_snapshot(manager, lambda s: not s["active"])
        assert stopped["csv_artifact"]["status"] == "complete"
        assert stopped["csv_artifact"]["rows_written"] == 1
        with target.open(encoding="utf-8", newline="") as file:
            assert [row["sequence"] for row in csv.DictReader(file)] == ["1"]
        assert calls == ["measure", "input-state", "identify"]
    finally:
        release_read.set()
        release_write.set()
        release_job.set()
    assert finish(manager, job["job_id"])["status"] == "completed"
    assert len(manager.history()) == 1


@pytest.mark.parametrize(("code", "details", "stopped"), [
    (None, {}, False),
    ("test_error", {}, False),
    ("cleanup_failed", {"cleanup_errors": [{"code": "cleanup_failed"}]}, True),
    ("test_error", {"cleanup_errors": [{"code": "cleanup_failed"}]}, True),
    ("test_error", {"input_state": "UNKNOWN"}, True),
    ("execution_failed", {}, True),
    ("trace_session_untrusted", {}, True),
    ("trace_cancel_feed_unconfirmed", {"feed_stop_unconfirmed": True}, True),
    ("protection_clear_unexpected_on", {
        "off_attempted": True, "input_state": "ON", "operator_action_required": True,
    }, True),
    ("protection_clear_unexpected_on", {
        "off_attempted": True, "input_state": "OFF", "operator_action_required": False,
    }, False),
])
def test_monitor_resumes_only_after_safe_foreground(manager, monkeypatch, code, details, stopped):
    current = context(manager, "simulate")
    reading, release = Event(), Event()
    reads = []

    def execute(command, snapshot, simulator, parameters=None):
        if command == "measure":
            reads.append(command)
            if len(reads) == 1:
                reading.set()
                assert release.wait(3)
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        if command in {"identify", "protection-clear"}:
            if code:
                raise LoadError(code, "Foreground failed", **details)
            return {"model": "test"}
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    payload = {"context_generation": current["context_generation"]}
    started = manager.start_monitor(payload)
    try:
        assert reading.wait(1)
        if code == "protection_clear_unexpected_on":
            job = manager.submit({
                "command": "protection-clear", "parameters": {"confirm": True},
                "runtime": {"mode": "simulate", "backend": "system",
                            "planning_model_id": current["planning_model_id"],
                            "context_generation": current["context_generation"]},
            })
        else:
            job = submit(manager, current, "identify")
        release.set()
        result = finish(manager, job["job_id"])
        assert result["status"] == ("failed" if code else "completed")
        if stopped:
            snapshot = wait_snapshot(manager, lambda s: not s["active"])
            assert snapshot["stale"] and snapshot["error"] == "monitor_untrusted"
            assert len(snapshot["samples"]) == len(reads) == 1
            assert snapshot["last_success"] == snapshot["samples"][0]["timestamp"]
        else:
            snapshot = wait_snapshot(manager, lambda s: len(s["samples"]) >= 2)
            assert snapshot["active"] and not snapshot["stale"]
            manager.stop_monitor({**payload, "monitor_id": started["monitor_id"]})
            wait_snapshot(manager, lambda s: not s["active"])
    finally:
        release.set()
    assert len(manager.history()) == 1


@pytest.mark.parametrize(("code", "stopped"), [("test_error", False), ("cleanup_failed", True)])
def test_monitor_waits_after_io_and_preserves_last_success_on_failure(manager, monkeypatch, code, stopped):
    current = context(manager, "simulate")
    times, ends = [], []

    def execute(command, snapshot, simulator):
        if command == "measure":
            times.append(monotonic())
            if len(times) == 2:
                raise LoadError(code, "Read failed")
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        ends.append(monotonic())
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    monitor = manager.start_monitor({"context_generation": current["context_generation"]})
    first = wait_snapshot(manager, lambda s: bool(s["samples"]))
    failed = wait_snapshot(manager, lambda s: s["error"] == code)
    assert failed["stale"] and failed["samples"] == first["samples"]
    assert failed["last_success"] == first["last_success"]
    assert times[1] - ends[0] >= 1.0
    if stopped:
        wait_snapshot(manager, lambda s: not s["active"])
    else:
        assert failed["active"]
    manager.stop_monitor({"context_generation": current["context_generation"],
                          "monitor_id": monitor["monitor_id"]})
    wait_snapshot(manager, lambda s: not s["active"])
    assert len(times) == 2 and manager.history() == []


def test_monitor_context_invalidation_and_shutdown_wait_for_read(manager, monkeypatch, tmp_path):
    current = context(manager, "simulate")
    entered, release = Event(), Event()

    def execute(command, snapshot, simulator):
        if command == "measure":
            entered.set()
            assert release.wait(3)
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    target = tmp_path / "context.csv"
    manager.start_monitor({"context_generation": current["context_generation"], "csv_output": {
        "pc_output_dir": str(tmp_path), "filename": target.name}})
    try:
        assert entered.wait(1)
        new = context(manager, "dry-run")
        assert manager.monitor_snapshot()["context_generation"] == new["context_generation"]
        assert manager.monitor_snapshot()["samples"] == []
        assert not manager.shutdown(timeout=0.01)
    finally:
        release.set()
    assert manager.shutdown()
    assert manager.monitor_snapshot()["samples"] == []
    # A context invalidated during I/O must not publish or write the late sample.
    with target.open(encoding="utf-8", newline="") as file:
        assert list(csv.DictReader(file)) == []
    target.unlink()  # Also verifies the recorder released the file on Windows.


def test_monitor_bounded_sample_retention(manager, monkeypatch, tmp_path):
    from electronicload_tool_webui import monitor

    current = context(manager, "simulate")
    reached, release = Event(), Event()
    count = 0

    def execute(command, snapshot, simulator):
        nonlocal count
        if command == "measure":
            count += 1
            if count == monitor.SAMPLE_LIMIT + 2:
                reached.set()
                assert release.wait(3)
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        return {"input_state": "OFF"}

    monkeypatch.setattr(monitor, "INTERVAL", 0)
    monkeypatch.setattr(commands, "execute", execute)
    payload = {"context_generation": current["context_generation"]}
    started = manager.start_monitor({**payload, "csv_output": {
        "pc_output_dir": str(tmp_path), "filename": "monitor.csv"}})
    try:
        assert reached.wait(10)
        manager.stop_monitor({**payload, "monitor_id": started["monitor_id"]})
    finally:
        release.set()
    stopped = wait_snapshot(manager, lambda s: not s["active"])
    assert len(stopped["samples"]) == 5000
    assert stopped["samples"][0]["sequence"] == 2
    assert stopped["samples"][-1]["sequence"] == 5001
    with (tmp_path / "monitor.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 5001 and rows[0]["sequence"] == "1"
    assert stopped["csv_artifact"]["status"] == "complete"
    assert manager.history() == []

    target = tmp_path / "monitor.csv"
    original = target.read_bytes()
    before = count
    manager.start_monitor({**payload, "csv_output": {
        "pc_output_dir": str(tmp_path), "filename": target.name}})
    duplicate = wait_snapshot(manager, lambda s: not s["active"])
    assert duplicate["error"] == "monitor_csv_exists"
    assert duplicate["csv_artifact"]["status"] == "not_confirmed"
    assert target.read_bytes() == original and count == before

    class FailedWriter(csv.DictWriter):
        def writerow(self, row):
            if isinstance(row.get("sequence"), int):
                raise OSError("Synthetic disk failure")
            return super().writerow(row)

    monkeypatch.setattr(csv, "DictWriter", FailedWriter)
    manager.start_monitor({**payload, "csv_output": {
        "pc_output_dir": str(tmp_path), "filename": "failed.csv"}})
    failed = wait_snapshot(manager, lambda s: not s["active"])
    assert failed["error"] == "monitor_csv_failed" and failed["last_trust_loss"] is None
    assert failed["csv_artifact"]["status"] == "incomplete" and failed["csv_artifact"]["rows_written"] == 0
    assert len((tmp_path / "failed.csv").read_text(encoding="utf-8").splitlines()) == 1
    assert manager.history() == []


@pytest.mark.parametrize("keep_open", [True, False])
@pytest.mark.parametrize("close_failed", [False, True])
def test_monitor_csv_close_during_shutdown(manager, monkeypatch, tmp_path, keep_open, close_failed):
    from pathlib import Path

    current = context(manager, "simulate")
    target = tmp_path / "drain.csv"
    entered, release = Event(), Event()
    real_open = Path.open

    class ClosingFile:
        def __init__(self, file):
            self.file = file

        def __getattr__(self, name):
            return getattr(self.file, name)

        def close(self):
            entered.set()
            assert release.wait(3)
            self.file.close()
            if close_failed:
                raise OSError("synthetic close failure")

    def open_file(path, *args, **kwargs):
        file = real_open(path, *args, **kwargs)
        return ClosingFile(file) if path == target and args and args[0] == "x" else file

    monkeypatch.setattr(Path, "open", open_file)
    manager.start_monitor({"context_generation": current["context_generation"],
                           "csv_output": {"pc_output_dir": str(tmp_path), "filename": target.name}})
    wait_snapshot(manager, lambda s: s.get("csv_artifact", {}).get("rows_written", 0) >= 1)
    try:
        assert not manager.shutdown(timeout=0.01, keep_open=keep_open)
        assert entered.wait(1)
    finally:
        release.set()
    stopped = wait_snapshot(manager, lambda s: not s["active"])
    assert stopped["csv_artifact"]["status"] == ("incomplete" if close_failed else "complete")
    if close_failed:
        assert stopped["error"] == "monitor_csv_failed"
        assert stopped["last_trust_loss"] is None
    if keep_open and close_failed:
        with pytest.raises(ShutdownIncomplete, match="Monitor CSV close failed"):
            manager.shutdown()
        assert manager.shutdown()
    elif keep_open:
        assert manager.shutdown()
    else:
        assert manager.shutdown_for_exit() is not close_failed


def test_system_query_simulator_is_persistent_and_separate(monkeypatch):
    from electronicload_tool_core.simulator import Simulator
    from electronicload_tool_webui import jobs

    system = Simulator()
    system.error_queue.extend([(-120, "First"), (-121, "Second")])
    monkeypatch.setattr(jobs, "Simulator", lambda: system)
    manager = JobManager()
    try:
        sim = context(manager, "simulate")
        for command in ("system-information", "measure", "input-state"):
            assert finish(manager, submit(manager, sim, command)["job_id"])["status"] == "completed"
        assert len(system.error_queue) == 2
        dry = context(manager, "dry-run")
        job = finish(manager, submit(manager, dry, "error")["job_id"])
        assert job["status"] == "completed" and len(system.error_queue) == 2
        sim = context(manager, "simulate")
        first = finish(manager, submit(manager, sim, "error")["job_id"])
        second = finish(manager, submit(manager, sim, "error")["job_id"])
        assert first["result"] == {"error_code": -120, "message": "First"}
        assert second["result"] == {"error_code": -121, "message": "Second"}
        assert not system.error_queue
    finally:
        assert manager.shutdown()

def test_workflow_running_samples_are_incremental(manager, monkeypatch):
    current = context(manager, "simulate")
    entered, advance, second, release = Event(), Event(), Event(), Event()
    rows = [{"sample_index": index, "voltage_v": 5.0} for index in range(1, 10_003)]

    def execute(command, snapshot, simulator, parameters, *, on_progress, **kwargs):
        on_progress(rows[0], None)
        entered.set()
        assert advance.wait(3)
        for row in rows[1:]:
            on_progress(row, None)
        second.set()
        assert release.wait(3)
        return {"samples": rows[2:], "sample_count": len(rows),
                "retained_sample_count": 10_000, "samples_truncated": True}

    monkeypatch.setattr(commands, "execute", execute)
    admitted = manager.submit({
        "command": "measure-log", "parameters": {"interval_s": 1, "count": len(rows)},
        "runtime": {"mode": "simulate", "backend": "system",
                    "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]},
    })
    job_id = admitted["job_id"]
    try:
        assert entered.wait(1)
        ref = manager.subscribe_job(job_id)
        marker, snapshot = manager.stream_snapshot(ref, None)
        assert snapshot["progress_offset"] == 0 and snapshot["progress_samples"] == rows[:1]
        assert "progress_samples" not in manager.history()[0]
        advance.set()
        assert second.wait(1)
        marker, snapshot = manager.stream_snapshot(ref, marker)
        assert snapshot["progress_offset"] == 2 and snapshot["progress_samples"] == rows[2:]
        assert snapshot["progress_limit"] == 10_000
        assert manager.stream_snapshot(ref, marker)[1] is None
        recovery = manager.get(job_id)
        assert recovery["progress_offset"] == 2 and recovery["progress_samples"] == rows[2:]
        assert manager.stream_snapshot(ref, None)[1]["progress_samples"] == recovery["progress_samples"]
    finally:
        advance.set()
        release.set()
    final = finish(manager, job_id)
    assert final["status"] == "completed" and final["result"]["samples"] == rows[2:]
    assert "progress_samples" not in final


def test_measure_until_reports_core_condition_progress_until_stop(manager, monkeypatch):
    from electronicload_tool_core import workflows

    current = context(manager, "simulate")
    waits = [(Event(), Event()), (Event(), Event())]
    now = 0
    original_wait = workflows._wait

    def controlled_wait(stop, duration):
        nonlocal now
        if duration:
            ready, resume = waits[now]
            ready.set()
            assert resume.wait(3)
            now += 1
        original_wait(stop, 0)

    monkeypatch.setattr(workflows, "monotonic", lambda: now)
    monkeypatch.setattr(workflows, "_wait", controlled_wait)
    job_id = manager.submit({
        "command": "measure-until", "parameters": {"interval_s": 1, "metric": "voltage", "operator": "ge",
                                                   "threshold": 10, "window_size": 3, "match_ratio": 66},
        "runtime": {"mode": "simulate", "backend": "system", "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]},
    })["job_id"]
    marker = None
    try:
        ref = manager.subscribe_job(job_id)
        for count, (ready, resume) in enumerate(waits, start=1):
            assert ready.wait(2)
            marker, snapshot = manager.stream_snapshot(ref, marker)
            assert snapshot["status"] == "running"
            assert snapshot["progress_samples"][0]["sample_index"] == count
            assert snapshot["progress_condition"] == {
                "window_size": 3, "window_sample_count": count, "matched_sample_count": count,
                "required_match_count": 2, "match_ratio": 66, "observed_match_ratio": 100.0,
            }
            assert manager.get(job_id)["progress_condition"] == snapshot["progress_condition"]
            assert "progress_condition" not in manager.history()[0]
            if count == len(waits):
                manager.cancel(job_id, {"context_generation": current["context_generation"]})
            resume.set()
    finally:
        for _, resume in waits:
            resume.set()
    final = finish(manager, job_id)
    assert final["status"] == "cancelled"
    assert "progress_condition" not in final
    assert final["error"]["details"]["condition_evaluation"] == snapshot["progress_condition"]


@pytest.mark.parametrize("csv_close_error", [False, True])
def test_trace_cancel_waits_for_cleanup_and_retained_terminal(manager, monkeypatch, tmp_path, csv_close_error):
    current = context(manager, "simulate")
    entered, stopping, release = Event(), Event(), Event()

    def execute(command, snapshot, simulator, parameters, *, trace_args, cancel):
        assert command == "trace-start"
        entered.set()
        assert cancel.wait(3)
        stopping.set()
        assert release.wait(3)
        details = {"feed": "NEVER"}
        if csv_close_error:
            details.update(csv_incomplete=True, csv_close_error="OSError")
        raise LoadError("trace_cancelled", "Cancelled.", 3, **details)

    monkeypatch.setattr(commands, "execute", execute)
    admitted = manager.submit({
        "command": "trace-start", "parameters": {"csv_output": {
            "pc_output_dir": str(tmp_path), "filename": "capture.csv",
            "format": "data", "time_columns": "",
        }} if csv_close_error else {},
        "runtime": {"mode": "simulate", "backend": "system",
                    "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]},
    })
    job_id = admitted["job_id"]
    try:
        assert entered.wait(1)
        ref = manager.subscribe_job(job_id)
        before, snapshot = manager.stream_snapshot(ref, None)
        assert snapshot["status"] == "running" and not snapshot["cancel_requested"]
        with pytest.raises(RequestError):
            manager.cancel(job_id, {"context_generation": current["context_generation"] + 1})
        manager.cancel(job_id, {"context_generation": current["context_generation"]})
        assert stopping.wait(1)
        after, snapshot = manager.stream_snapshot(ref, before)
        assert snapshot["cancel_requested"] and snapshot["status"] == "running"
        assert manager.stream_snapshot(ref, after)[1] is None
        with pytest.raises(RequestError) as busy:
            submit(manager, current)
        assert busy.value.status == 409
        assert not manager.shutdown(timeout=0.01)
    finally:
        release.set()
    final = finish(manager, job_id)
    assert final["status"] == ("failed" if csv_close_error else "cancelled")
    if csv_close_error:
        assert final["error"]["details"]["csv_close_error"] == "OSError"
        assert final["csv_artifact"] == {"filename": "capture.csv", "status": "incomplete"}
        assert "trace_safety" not in manager.context()
    manager.clear()
    assert manager.stream_snapshot(ref, after)[1] == final
    with pytest.raises(RequestError):
        manager.get(job_id)
    if csv_close_error:
        with pytest.raises(ShutdownIncomplete, match="CSV close failed"):
            manager.shutdown()
    assert manager.shutdown()


@pytest.mark.parametrize("untrusted", [False, True])
@pytest.mark.parametrize("timed_out", [False, True])
def test_shutdown_trace_cleanup_failure_preserves_recovery(manager, monkeypatch, untrusted, timed_out):
    current = context(manager, "simulate")
    entered, release = Event(), Event()

    def execute(command, snapshot, simulator, parameters=None, **kwargs):
        if command == "trace-start":
            entered.set()
            assert kwargs["cancel"].wait(3)
            assert release.wait(3)
            if untrusted:
                raise LoadError("trace_session_untrusted", "Lost.", 3, input_state="UNKNOWN")
            raise LoadError("trace_cancel_feed_unconfirmed", "Feed active.", 3,
                            feed="NEXT", feed_stop_unconfirmed=True)
        if command == "input-state":
            return {"input_state": "OFF"}
        assert command == "trace-configure"
        return {"source": "VOLT"}

    monkeypatch.setattr(commands, "execute", execute)
    job_id = submit(manager, current, "trace-start")["job_id"]
    assert entered.wait(1)
    if timed_out:
        try:
            assert not manager.shutdown(timeout=0.01)
            with pytest.raises(RequestError) as pending:
                submit(manager, current, "input-state")
            assert pending.value.status == 503
        finally:
            release.set()
    else:
        release.set()
        with pytest.raises(ShutdownIncomplete, match="TRACE"):
            manager.shutdown()
    final = finish(manager, job_id)
    assert final["status"] == "failed" and final["cancel_requested"]
    assert not manager.monitor_snapshot()["active"]
    manager.clear()
    context(manager, "dry-run")
    current = context(manager, "simulate")
    if not timed_out:
        with pytest.raises(ShutdownIncomplete, match="TRACE"):
            manager.shutdown()
    # No second Quit is needed to unlock the original recovery gates.
    with pytest.raises(RequestError) as refused:
        submit(manager, current, "measure")
    assert refused.value.status == 409
    if untrusted:
        with pytest.raises(RequestError):
            submit(manager, current, "input-state")
        # The standalone process's already-initiated exit must report failure
        # rather than loop forever or attempt further instrument operations.
        assert not manager.shutdown_for_exit()
        return
    assert finish(manager, submit(manager, current, "input-state")["job_id"])["status"] == "completed"
    configured = manager.submit({"command": "trace-configure",
        "parameters": {"source": "VOLT", "points": 2, "interval_s": 1},
        "runtime": {"mode": "simulate", "backend": "system",
                    "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]}})
    assert finish(manager, configured["job_id"])["status"] == "completed"
    assert "trace_safety" not in manager.context()
    assert manager.shutdown()


@pytest.mark.parametrize("untrusted", [False, True])
def test_trace_recovery_survives_context_changes(manager, monkeypatch, untrusted):
    current = context(manager, "simulate")

    def execute(command, snapshot, simulator, parameters=None, **kwargs):
        if command == "trace-start":
            if untrusted:
                raise LoadError("trace_session_untrusted", "Lost.", 3, input_state="UNKNOWN")
            raise LoadError("trace_cancel_feed_unconfirmed", "Feed active.", 3,
                            feed="NEXT", feed_stop_unconfirmed=True)
        if command == "input-state":
            return {"input_state": "OFF"}
        assert command == "trace-configure"
        return {"source": "VOLT"}

    monkeypatch.setattr(commands, "execute", execute)
    failure = finish(manager, submit(manager, current, "trace-start")["job_id"])
    assert failure["status"] == "failed"
    expected = "session_untrusted" if untrusted else "restricted_recovery"
    assert manager.context()["trace_safety"]["state"] == expected
    policy = manager.context()
    assert policy["allowed_commands"] == ([] if untrusted else ["input-off", "input-state"])
    assert policy["monitor_allowed"] is False
    assert failure["context_availability"]["allowed_commands"] == policy["allowed_commands"]
    assert failure["context_availability"]["trace_safety"] == policy["trace_safety"]
    assert failure["context_availability"]["trace_safety_revision"] == policy["trace_safety_revision"]
    context(manager, "dry-run")
    current = context(manager, "simulate")
    assert manager.context()["trace_safety"]["state"] == expected
    with pytest.raises(RequestError):
        submit(manager, current, "measure")
    with pytest.raises(RequestError):
        manager.start_monitor({"context_generation": current["context_generation"]})
    if untrusted:
        with pytest.raises(RequestError):
            submit(manager, current, "input-state")
        return
    confirmed = finish(manager, submit(manager, current, "input-state")["job_id"])
    assert confirmed["status"] == "completed"
    assert confirmed["context_availability"]["allowed_commands"] == ["input-off", "input-state", "trace-configure"]
    assert confirmed["context_availability"]["trace_safety_revision"] > policy["trace_safety_revision"]
    admitted = manager.submit({"command": "trace-configure",
        "parameters": {"source": "VOLT", "points": 2, "interval_s": 1},
        "runtime": {"mode": "simulate", "backend": "system",
                    "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]}})
    recovered = finish(manager, admitted["job_id"])
    assert recovered["status"] == "completed"
    assert recovered["context_availability"]["trace_safety"] is None
    assert (recovered["context_availability"]["trace_safety_revision"]
            > confirmed["context_availability"]["trace_safety_revision"])
    assert "trace_safety" not in manager.context()
    assert manager.context()["monitor_allowed"] is True
    assert "measure" in manager.context()["allowed_commands"]


@pytest.mark.parametrize("origin_mode", ["live", "simulate"])
def test_trace_failure_does_not_stop_other_mode_monitor(manager, monkeypatch, origin_mode):
    from electronicload_tool_core.visa import mark_session_untrusted

    resource = "ASRL999::INSTR"

    def select_mode(mode):
        return manager.update_context({
            "mode": mode, "context_generation": manager.context()["context_generation"],
            **({"resource": resource} if mode == "live" else {}),
        })

    def admit(current, command):
        runtime = {"mode": current["mode"], "backend": "system",
                   "context_generation": current["context_generation"]}
        if current["mode"] == "live":
            runtime.update(resource=current["resource"], expected_model_id=current["expected_model_id"])
        else:
            runtime["planning_model_id"] = current["planning_model_id"]
        return manager.submit({"command": command, "parameters": {}, "runtime": runtime})

    entered, release = Event(), Event()

    def execute(command, snapshot, simulator, parameters=None, **kwargs):
        if command == "trace-start":
            entered.set()
            assert release.wait(3)
            if snapshot["mode"] == "simulate":
                mark_session_untrusted(simulator)
            raise LoadError("trace_session_untrusted", "Lost.", 3, input_state="UNKNOWN")
        if command == "measure":
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        assert command == "input-state"
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    original = select_mode(origin_mode)
    job = admit(original, "trace-start")
    try:
        assert entered.wait(1)
        other = select_mode("simulate" if origin_mode == "live" else "live")
        started = manager.start_monitor({"context_generation": other["context_generation"]})
        assert started["status"] == "busy"
        release.set()
        assert finish(manager, job["job_id"])["status"] == "failed"
        assert "trace_safety" not in manager.context()
        snapshot = wait_snapshot(manager, lambda value: bool(value["samples"]))
        assert snapshot["active"] and snapshot["error"] is None
        # A subsequent successful job must not confuse LIVE with the
        # untrusted simulator or remove the restriction on the original mode.
        assert finish(manager, admit(other, "measure")["job_id"])["status"] == "completed"
        snapshot = wait_snapshot(manager, lambda value: len(value["samples"]) >= 2)
        assert snapshot["active"] and not snapshot["stale"]
        manager.stop_monitor({"context_generation": other["context_generation"],
                              "monitor_id": started["monitor_id"]})
        wait_snapshot(manager, lambda value: not value["active"])
        original = select_mode(origin_mode)
        assert manager.context()["trace_safety"]["state"] == "session_untrusted"
        with pytest.raises(RequestError):
            admit(original, "measure")
        with pytest.raises(RequestError):
            manager.start_monitor({"context_generation": original["context_generation"]})
    finally:
        release.set()



def test_protection_warning_survives_history_and_monitor_recovery(manager, monkeypatch):
    resource = "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR"
    equivalent = "USB0::65535::1::SYNTHETIC::0::INSTR"

    def live(target):
        return manager.update_context({"mode": "live", "resource": target,
                                       "context_generation": manager.context()["context_generation"]})

    current = live(resource)
    input_state = "ON"
    monitor_states = []
    untrusted = False

    def execute(command, snapshot, simulator, parameters=None):
        if command == "protection-clear":
            raise LoadError("protection_clear_unexpected_on", "OFF unconfirmed.", 3,
                            clear_attempted=True, off_attempted=True, input_state="ON",
                            operator_action_required=True)
        if command == "measure":
            return {"voltage_v": 5, "current_a": 0, "power_w": 0}
        if command == "input-state":
            if untrusted:
                raise LoadError("query_failed", "Untrusted.", 3, partial={"input_state": "OFF"})
            return {"input_state": monitor_states.pop(0) if monitor_states else input_state}
        pytest.fail("Unexpected dispatch")

    monkeypatch.setattr(commands, "execute", execute)
    monkeypatch.setattr("electronicload_tool_webui.monitor.INTERVAL", 0.01)

    def run(command, parameters=None):
        accepted = manager.submit({"command": command, "parameters": parameters or {},
                                   "runtime": {"mode": "live", "backend": "system",
                                               "resource": current["resource"],
                                               "expected_model_id": current["expected_model_id"],
                                               "context_generation": current["context_generation"]}})
        return finish(manager, accepted["job_id"])

    unsafe = run("protection-clear", {"confirm": True})
    warning = unsafe["protection_safety"]
    assert warning["required"]
    manager.clear()
    assert manager.history() == []
    assert manager.context()["protection_safety"] == warning
    unsafe = run("protection-clear", {"confirm": True})
    for _ in range(100):
        assert run("input-state")["protection_safety"]["required"]
    assert len(manager.history()) == 100
    assert unsafe["job_id"] not in {item["job_id"] for item in manager.history()}
    assert manager.context()["protection_safety"] == warning
    assert live(equivalent)["protection_safety"] == warning
    assert not live("USB0::0xFFFF::0x0001::SYNTHETIC::1::INSTR")["protection_safety"]["required"]
    assert not live("ASRL998::INSTR")["protection_safety"]["required"]
    assert not context(manager, "simulate")["protection_safety"]["required"]
    assert not context(manager, "dry-run")["protection_safety"]["required"]
    current = live(equivalent)
    assert current["protection_safety"] == warning

    monitor_states.extend(["OFF", "ON"])
    started = manager.start_monitor({"context_generation": current["context_generation"]})
    observed = wait_snapshot(manager, lambda value: len(value["samples"]) >= 2)
    assert [row["input_state"] for row in observed["samples"][:2]] == ["OFF", "ON"]
    assert not observed["protection_safety"]["required"]
    assert observed["protection_safety"]["revision"] > warning["revision"]
    manager.stop_monitor({"context_generation": current["context_generation"],
                          "monitor_id": started["monitor_id"]})
    wait_snapshot(manager, lambda value: not value["active"])
    assert not manager.context()["protection_safety"]["required"]
    assert not manager.monitor_snapshot()["protection_safety"]["required"]
    current = live(resource)
    assert not current["protection_safety"]["required"]

    assert run("protection-clear", {"confirm": True})["protection_safety"]["required"]
    untrusted = True
    failed = run("input-state")
    assert failed["protection_safety"]["required"] and failed["live_trust_lost"]
    untrusted = False
    input_state = "OFF"
    resolved = run("input-state")["protection_safety"]
    assert not resolved["required"]
    input_state = "ON"
    assert run("input-state")["protection_safety"] == resolved
    assert manager.context()["protection_safety"] == resolved


@pytest.mark.parametrize("target,required", [
    ("USB0::65535::1::SYNTHETIC::0::INSTR", True),
    ("USB0::65535::1::SYNTHETIC::1::INSTR", False),
])
def test_protection_terminal_projects_current_context(manager, monkeypatch, target, required):
    original = "USB0::0xFFFF::0x0001::SYNTHETIC::INSTR"

    def live(resource):
        return manager.update_context({"mode": "live", "resource": resource,
                                       "context_generation": manager.context()["context_generation"]})

    old = live(original)
    entered, release = Event(), Event()

    def execute(command, snapshot, simulator, parameters=None):
        assert command == "protection-clear" and snapshot == old
        entered.set()
        assert release.wait(3)
        raise LoadError("protection_clear_unexpected_on", "OFF unconfirmed.", 3,
                        clear_attempted=True, off_attempted=True, input_state="ON",
                        operator_action_required=True)

    monkeypatch.setattr(commands, "execute", execute)
    accepted = manager.submit({"command": "protection-clear", "parameters": {"confirm": True},
                               "runtime": {"mode": "live", "backend": "system", "resource": original,
                                           "expected_model_id": old["expected_model_id"],
                                           "context_generation": old["context_generation"]}})
    try:
        assert entered.wait(1)
        current = live(target)
        assert not current["protection_safety"]["required"]
    finally:
        release.set()
    terminal = finish(manager, accepted["job_id"])
    assert terminal["context"] == old
    assert terminal["protection_safety"]["required"]
    projection = terminal["context_availability"]
    assert projection["context_generation"] == current["context_generation"]
    assert projection["protection_safety"] == manager.context()["protection_safety"]
    assert projection["protection_safety"]["required"] is required


@pytest.mark.parametrize("outcome", ["stopped", "completed", "cleanup", "csv",
                                     "visa", "visa_completed", "csv_completed", "csv_pre_execution",
                                     "cleanup_timeout", "csv_other_context", "cleanup_csv_retry"])
def test_workflow_stop_retains_slot_and_terminal_evidence(manager, monkeypatch, tmp_path, outcome):
    if outcome == "csv_other_context":
        def fail_trace(*args, **kwargs):
            raise LoadError("trace_session_untrusted", "Lost.", 3, input_state="UNKNOWN")

        monkeypatch.setattr(commands, "execute", fail_trace)
        live = manager.update_context({"mode": "live", "resource": "ASRL999::INSTR",
                                       "context_generation": 0})
        trace = manager.submit({"command": "trace-start", "parameters": {}, "runtime": {
            "mode": "live", "backend": "system", "resource": live["resource"],
            "expected_model_id": live["expected_model_id"],
            "context_generation": live["context_generation"]}})
        assert finish(manager, trace["job_id"])["status"] == "failed"
        assert manager.context()["trace_safety"]["state"] == "session_untrusted"
    current = context(manager, "simulate")
    entered, stopping, release = Event(), Event(), Event()
    recovery_entered, recovery_release = Event(), Event()

    def execute(command, snapshot, simulator, parameters=None, **kwargs):
        if command == "input-state":
            if outcome == "cleanup_csv_retry":
                recovery_entered.set()
                assert recovery_release.wait(3)
            return {"input_state": "OFF"}
        assert command == "cc-discharge"
        entered.set()
        assert kwargs["cancel"].wait(3)
        stopping.set()
        assert release.wait(3)
        if outcome == "completed":
            return {"input_state": "OFF", "csv_written": True}
        if outcome in {"cleanup", "cleanup_timeout", "cleanup_csv_retry"}:
            details = ({"csv_incomplete": True, "csv_close_error": "OSError"}
                       if outcome == "cleanup_csv_retry" else {})
            raise LoadError("workflow_cleanup_unconfirmed", "OFF unconfirmed", 3, input_state="ON",
                            cleanup={"required": True, "attempted": True, "off_confirmed": False},
                            **details)
        if outcome == "csv_pre_execution":
            raise LoadError("workflow_csv_failed", "CSV preparation and close failed.", 3,
                            input_state="UNKNOWN", workflow_execution_started=False,
                            cleanup={"required": False, "off_confirmed": False},
                            csv_incomplete=True, csv_close_error="OSError", stop_reason="error")
        details = {"input_state": "OFF", "cleanup": {"required": True, "off_confirmed": True},
                   "stop_reason": "stopped"}
        if outcome in {"csv", "csv_completed", "csv_other_context"}:
            details.update(csv_incomplete=True, csv_close_error="OSError")
        if outcome in {"visa", "visa_completed"}:
            details.update(cleanup_errors=[{"code": "cleanup_failed", "message": "Could not close session."}])
        if outcome in {"visa_completed", "csv_completed", "csv_other_context"}:
            details["stop_reason"] = "voltage_cutoff"
            if outcome in {"csv_completed", "csv_other_context"}:
                raise LoadError("workflow_csv_failed", "CSV close failed.", 3, **details)
            raise LoadError("cleanup_failed", "VISA cleanup failed.", 3, **details)
        raise LoadError("stopping", "Stopped", 3, **details)

    monkeypatch.setattr(commands, "execute", execute)
    accepted = manager.submit({
        "command": "cc-discharge",
        "parameters": {"current": 0.1, "cutoff_voltage": 4.5, "timeout_s": 1,
                       "confirm_input_on": True, "csv_output": {"pc_output_dir": str(tmp_path), "filename": "run.csv"}},
        "runtime": {"mode": "simulate", "backend": "system", "planning_model_id": current["planning_model_id"],
                    "context_generation": current["context_generation"]}})
    job_id = accepted["job_id"]
    quit_fault = outcome in {"visa", "visa_completed", "csv_completed", "csv_pre_execution",
                             "csv_other_context", "cleanup_timeout", "cleanup_csv_retry"}
    try:
        assert entered.wait(1)
        if quit_fault:
            # Quit itself requests Stop; the slot stays owned through cleanup.
            assert not manager.shutdown(timeout=0.01)
        else:
            manager.cancel(job_id, {"context_generation": current["context_generation"]})
        assert stopping.wait(1)
        assert manager.get(job_id)["cancel_requested"] and manager.get(job_id)["status"] == "running"
        with pytest.raises(RequestError) as exc:
            submit(manager, current)
        assert exc.value.status == (503 if quit_fault else 409)
    finally:
        release.set()
    job = finish(manager, job_id)
    assert job["status"] == {"stopped": "cancelled", "completed": "completed"}.get(outcome, "failed")
    assert job["load_mutation_possible"] is (outcome != "csv_pre_execution")
    if outcome in {"csv", "csv_completed", "csv_pre_execution", "csv_other_context"}:
        assert job["csv_artifact"]["status"] == "incomplete"
    if outcome == "cleanup_csv_retry":
        assert job["error"]["details"]["csv_close_error"] == "OSError"
        assert job["csv_artifact"]["status"] == "incomplete"
        manager.clear()
        recovery = submit(manager, current, "input-state")
        try:
            assert recovery_entered.wait(1)
            assert not manager.shutdown(timeout=0.01)
        finally:
            recovery_release.set()
        assert finish(manager, recovery["job_id"])["status"] == "completed"
        assert manager.context()["load_safety"]["state"] is None
        with pytest.raises(ShutdownIncomplete, match="Job CSV close failed"):
            manager.shutdown()
        assert manager.shutdown()
        return
    if quit_fault and outcome != "cleanup_timeout":
        with pytest.raises(RequestError) as pending:
            submit(manager, current)
        assert pending.value.status == 503
        with pytest.raises(RequestError) as pending_monitor:
            manager.start_monitor({"context_generation": current["context_generation"]})
        assert pending_monitor.value.status == 503
        if outcome == "csv_pre_execution":
            assert job["error"]["details"]["workflow_execution_started"] is False
            assert not job["live_trust_lost"]
        else:
            assert job["error"]["details"]["input_state"] == "OFF"
            assert job["error"]["details"]["cleanup"]["off_confirmed"]
        assert manager.context()["load_safety"]["state"] is None
        manager.clear()
        expected = "CSV close failed" if outcome.startswith("csv_") else "VISA cleanup failed"
        with pytest.raises(ShutdownIncomplete, match=expected) as warning:
            manager.shutdown()
        if outcome == "csv_other_context":
            assert "TRACE" in str(warning.value)
            assert finish(manager, submit(manager, current, "input-state")["job_id"])["status"] == "completed"
            # The old LIVE restriction survives; final exit must not claim clean cleanup.
            assert not manager.shutdown_for_exit()
            return
        # The failed attempt keeps the server available, with no invented OFF warning.
        assert finish(manager, submit(manager, current, "input-state")["job_id"])["status"] == "completed"
    if outcome in {"cleanup", "cleanup_timeout"}:
        warning = manager.context()["load_safety"]
        assert warning["state"] == "off_unconfirmed"
        manager.clear()
        assert manager.context()["load_safety"] == warning
        assert context(manager, "dry-run")["load_safety"]["state"] is None
        current = context(manager, "simulate")
        assert current["load_safety"] == warning and not current["monitor_allowed"]
        if outcome == "cleanup":
            with pytest.raises(ShutdownIncomplete, match="Input OFF"):
                manager.shutdown()
        with pytest.raises(RequestError) as restricted:
            submit(manager, current)
        assert restricted.value.status == 409
        assert finish(manager, submit(manager, current, "input-state")["job_id"])["status"] == "completed"
        assert manager.context()["load_safety"]["state"] is None
    assert manager.shutdown()


def test_cancel_queued_sequence_without_dispatching_after_monitor_io(manager, monkeypatch):
    current = context(manager, "simulate")
    reading, release = Event(), Event()
    calls = []

    def execute(command, snapshot, simulator, parameters=None, **kwargs):
        calls.append(command)
        if command == "measure":
            reading.set()
            assert release.wait(3)
            return {"voltage_v": 5.0, "current_a": 0.1, "power_w": 0.5}
        assert command == "input-state"
        return {"input_state": "OFF"}

    monkeypatch.setattr(commands, "execute", execute)
    origin = {"context_generation": current["context_generation"]}
    monitor = manager.start_monitor(origin)
    try:
        assert reading.wait(1)
        accepted = manager.submit({
            "command": "sequence", "parameters": {"document": {"version": 1, "loop_count": 1,
                "steps": [{"action": "measure", "arguments": {}}]}},
            "runtime": {"mode": "simulate", "backend": "system",
                        "planning_model_id": current["planning_model_id"], **origin}})
        job_id = accepted["job_id"]
        manager.cancel(job_id, origin)
        assert manager.get(job_id)["cancel_requested"]
    finally:
        release.set()
    job = finish(manager, job_id)
    assert job["status"] == "cancelled"
    assert not job["load_mutation_possible"]
    assert "sequence" not in calls
    manager.stop_monitor({**origin, "monitor_id": monitor["monitor_id"]})
    wait_snapshot(manager, lambda s: not s["active"])



@pytest.mark.parametrize("command", ["sequence", "cc-timed-load", "cc-discharge"])
@pytest.mark.parametrize("close_failed", [False, True])
def test_load_recovery_distinguishes_off_refusal_from_untrusted_close(manager, monkeypatch, command, close_failed):
    resource = "ASRL999::INSTR"
    current = manager.update_context({"mode": "live", "resource": resource, "context_generation": 0})
    settings = {
        "sequence": {"document": {"version": 1, "loop_count": 1, "steps": [
            {"action": "set-cc", "arguments": {"current": 0.1, "range": "low"}},
            {"action": "input-on", "arguments": {}}, {"action": "input-off", "arguments": {}}]},
            "confirm_input_on": True},
        "cc-timed-load": {"current": 0.1, "range": "low", "duration_s": 5, "confirm_input_on": True},
        "cc-discharge": {"current": 0.1, "range": "low", "cutoff_voltage": 4.5, "interval_s": 0.5,
                         "timeout_s": 6, "cutoff_capacity_ah": 0.00010, "confirm_input_on": True},
    }
    calls = []

    def execute(name, snapshot, simulator, parameters=None, **kwargs):
        calls.append(name)
        if name == "input-state":
            return {"input_state": "OFF"}
        assert name == command
        details = {"input_state": "UNKNOWN",
                   "cleanup": {"required": True, "attempted": True, "off_confirmed": False,
                               "error": {"code": "input_off_not_confirmed"}},
                   "original_error": {"code": "stopping"}}
        if close_failed:
            details["cleanup_errors"] = [{"code": "cleanup_failed", "message": "Could not close session."}]
        code = "sequence_cleanup_unconfirmed" if name == "sequence" else "workflow_cleanup_unconfirmed"
        raise LoadError(code, "OFF unconfirmed.", 3, **details)

    monkeypatch.setattr(commands, "execute", execute)

    def submit_live(name, parameters=None):
        return manager.submit({"command": name, "parameters": parameters or {}, "runtime": {
            "mode": "live", "backend": "system", "resource": current["resource"],
            "expected_model_id": current["expected_model_id"],
            "context_generation": current["context_generation"]}})

    failed = finish(manager, submit_live(command, settings[command])["job_id"])
    assert failed["status"] == "failed"
    warning = manager.context()["load_safety"]
    assert warning["state"] == ("session_untrusted" if close_failed else "off_unconfirmed")
    manager.clear()
    # Context changes and equivalent addresses do not erase unresolved warnings.
    current = manager.update_context({"mode": "live", "resource": "ASRL998::INSTR",
                                      "context_generation": current["context_generation"]})
    assert current["load_safety"]["state"] is None
    current = manager.update_context({"mode": "live", "resource": "ASRL0999::INSTR",
                                      "context_generation": current["context_generation"]})
    assert current["load_safety"] == warning and not current["monitor_allowed"]
    with pytest.raises(RequestError):
        manager.start_monitor({"context_generation": current["context_generation"]})
    with pytest.raises(ShutdownIncomplete):
        manager.shutdown()
    with pytest.raises(RequestError):
        submit_live("measure")
    if close_failed:
        assert not current["allowed_commands"]
        for name in ("input-state", "input-off"):
            with pytest.raises(RequestError):
                submit_live(name)
        assert calls == [command]
    else:
        assert set(current["allowed_commands"]) == {"input-state", "input-off"}
        assert finish(manager, submit_live("input-state")["job_id"])["status"] == "completed"
        assert manager.context()["load_safety"]["state"] is None


def test_monitor_csv_secondary_directory_query_failure_is_reported(manager, monkeypatch, tmp_path):
    from pathlib import Path

    current = context(manager, "simulate")
    target = tmp_path / "monitor.csv"
    real_open, real_is_dir = Path.open, Path.is_dir

    def open_file(path, *args, **kwargs):
        if path == target and args and args[0] == "x":
            raise PermissionError(13, "denied", str(target))
        return real_open(path, *args, **kwargs)

    def is_dir(path):
        if path == target:
            raise PermissionError(13, "denied", str(target))
        return real_is_dir(path)

    monkeypatch.setattr(Path, "open", open_file)
    monkeypatch.setattr(Path, "is_dir", is_dir)
    manager.start_monitor({"context_generation": current["context_generation"],
                           "csv_output": {"pc_output_dir": str(tmp_path),
                                          "filename": target.name}})
    stopped = wait_snapshot(manager, lambda s: not s["active"])
    assert stopped["error"] == "monitor_csv_failed"
    assert stopped["csv_artifact"]["status"] == "not_confirmed"
    assert str(tmp_path) not in str(stopped)
