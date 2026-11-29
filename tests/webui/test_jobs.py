"""Single slot, snapshots, bounded history, and cooperative shutdown."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep

import pytest

from electronicload_tool_core.errors import LoadError
from electronicload_tool_webui import commands
from electronicload_tool_webui.jobs import JobManager, RequestError


@pytest.fixture
def manager():
    instance = JobManager()
    yield instance
    assert instance.shutdown()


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
        if job["status"] in {"completed", "failed"}:
            return job
        sleep(0.002)
    pytest.fail("Job did not finish.")


def test_atomic_admission_context_and_shutdown(manager, monkeypatch):
    entered, release = Event(), Event()
    old = context(manager, "simulate")

    def execute(command, snapshot, simulator):
        entered.set()
        assert release.wait(3)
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
    assert result["context"] == old and result["result"]["mode"] == "simulate"
    assert manager.context() == new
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
