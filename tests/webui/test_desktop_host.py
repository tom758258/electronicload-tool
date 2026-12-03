"""Desktop ownership tests use simulated or fake work only."""

import json
from queue import Queue
import os
from threading import Thread
from types import SimpleNamespace

import pytest

from electronicload_tool_webui import _desktop_host as host
from electronicload_tool_webui.jobs import ShutdownIncomplete


def test_private_pipe_accepts_only_shutdown_and_reports_eof():
    read_fd, write_fd = os.pipe()
    commands = Queue()
    try:
        thread = Thread(target=host.read_commands, args=(read_fd, commands))
        thread.start()
        os.write(write_fd, b'not json\n{"command":"other"}\n{"command":"shutdown","extra":1}\n')
        os.write(write_fd, b"x" * 4200 + b'{"command":"shutdown"}\n')
        os.write(write_fd, b'{"command":"shut')
        os.write(write_fd, b'down"}\n')
        os.close(write_fd)
        write_fd = None
        thread.join(3)
        assert not thread.is_alive()
        assert commands.get_nowait() == "shutdown"
        assert commands.get_nowait() == "eof"
        assert commands.empty()
    finally:
        os.close(read_fd)
        if write_fd is not None:
            os.close(write_fd)


@pytest.mark.parametrize("failure", ["timeout", "cleanup"])
@pytest.mark.parametrize("listener_exits", [False, True])
def test_shutdown_incomplete_keeps_runtime_and_can_retry(failure, listener_exits, capsys):
    attempts = []

    def drain(timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            if failure == "cleanup":
                raise ShutdownIncomplete("Input OFF unconfirmed")
            return False
        return True

    server = SimpleNamespace(should_exit=False, shutdown_incomplete=False)
    # The socket may close before the server thread returns.
    sock = SimpleNamespace(fileno=lambda: -1 if listener_exits and attempts else 1)
    runtime = SimpleNamespace(manager=SimpleNamespace(shutdown=drain), server=server, socket=sock)
    thread = SimpleNamespace(join=lambda: None, is_alive=lambda: not server.should_exit)
    if listener_exits:
        with pytest.raises(RuntimeError, match="WebUI listener exited during shutdown"):
            host.request_shutdown(runtime, thread)
        assert not capsys.readouterr().out
        assert len(attempts) == 1
        return
    assert not host.request_shutdown(runtime, thread)
    assert not server.should_exit
    assert json.loads(capsys.readouterr().out)["event"] == "shutdown_incomplete"
    assert host.request_shutdown(runtime, thread)
    assert server.should_exit
    assert len(attempts) == 2


def test_server_exit_fault_cannot_be_reported_as_clean(capsys):
    server = SimpleNamespace(should_exit=False, shutdown_incomplete=True)
    runtime = SimpleNamespace(manager=SimpleNamespace(shutdown=lambda timeout: True), server=server)
    thread = SimpleNamespace(join=lambda: None, is_alive=lambda: False)
    with pytest.raises(RuntimeError, match="Server exited with incomplete cleanup"):
        host.request_shutdown(runtime, thread)
    assert not capsys.readouterr().out


def test_shutdown_waits_for_server_after_owned_work_drains(monkeypatch, capsys):
    """Exercise an outstanding native dialog request on the actual owned server."""
    import re
    from threading import Event
    from time import monotonic, sleep
    from urllib.request import build_opener, ProxyHandler, Request

    from electronicload_tool_webui import desktop
    from electronicload_tool_webui.server import bind_local_socket, create_runtime

    entered, release, finished = Event(), Event(), Event()
    responses, outcomes, errors = [], [], []

    def picker(locale):
        entered.set()
        assert release.wait(8)
        return None

    monkeypatch.setattr(desktop, "select_directory_with_dialog", picker)
    # Bound the old join-timeout path for a fast regression check; current
    # Host must wait for the actual terminal result regardless of this value.
    monkeypatch.setattr(host, "SERVER_JOIN_TIMEOUT", 0.01, raising=False)
    opener = build_opener(ProxyHandler({}))
    with bind_local_socket(0) as sock:
        runtime = create_runtime(sock)
        server = Thread(target=runtime.run)
        server.start()
        request_thread = shutdown = None
        try:
            deadline = monotonic() + 5
            while not runtime.ready() and monotonic() < deadline:
                sleep(0.02)
            assert runtime.ready()
            with opener.open(runtime.url, timeout=3) as response:
                token = re.search(r'name="webui-session" content="([^"]+)"',
                                  response.read().decode())[1]
            request = Request(runtime.url + "/api/pc-output/select-folder", data=b"{}",
                              headers={"Content-Type": "application/json", "Origin": runtime.url,
                                       "X-WebUI-Session": token})

            def select():
                try:
                    with opener.open(request, timeout=8) as response:
                        responses.append(json.load(response))
                except Exception as exc:
                    errors.append(exc)

            def quit_host():
                try:
                    outcomes.append(host.request_shutdown(runtime, server))
                finally:
                    finished.set()

            request_thread = Thread(target=select)
            request_thread.start()
            assert entered.wait(3)
            shutdown = Thread(target=quit_host)
            shutdown.start()
            deadline = monotonic() + 3
            while not runtime.server.should_exit and monotonic() < deadline:
                sleep(0.01)
            assert runtime.server.should_exit
            assert not finished.wait(0.05)
            assert not capsys.readouterr().out
        finally:
            release.set()
            if request_thread is not None:
                request_thread.join(8)
            runtime.server.should_exit = True
            server.join(8)
            if shutdown is not None:
                shutdown.join(8)
        assert not errors
        assert responses == [{"selected": False, "folder_path": None}]
        assert outcomes == [True]
        assert not server.is_alive() and not shutdown.is_alive()


@pytest.mark.parametrize("close_failed", [False, True])
@pytest.mark.parametrize("during_quit", [None, "timeout", "completed_drain",
                                         "after_warning", "eof_after_warning", "retry_after_warning"])
def test_host_drains_monitor_after_unexpected_listener_exit(
        monkeypatch, tmp_path, capsys, close_failed, during_quit):
    """A real owned server fails before its normal shutdown, with SIM work active."""
    import asyncio
    import sys
    from threading import Event
    from time import monotonic, sleep

    from electronicload_tool_webui.server import bind_local_socket, create_runtime

    sock = bind_local_socket(0)
    runtime = create_runtime(sock)
    fail_listener = Event()
    original_emit = host.emit
    commands_ready = Queue()
    after_warning = during_quit in {"after_warning", "eof_after_warning", "retry_after_warning"}
    owned_attempts = 0

    if close_failed:
        from pathlib import Path

        real_open = Path.open

        class CloseFailure:
            def __init__(self, file):
                self.file = file

            def __getattr__(self, name):
                return getattr(self.file, name)

            def close(self):
                self.file.close()
                raise OSError("injected Monitor close failure")

        def open_file(target, *args, **kwargs):
            file = real_open(target, *args, **kwargs)
            if target == (tmp_path / "monitor.csv").resolve() and args and args[0] == "x":
                return CloseFailure(file)
            return file

        monkeypatch.setattr(Path, "open", open_file)

    async def fail_main_loop():
        deadline = monotonic() + 8
        while not fail_listener.is_set() and monotonic() < deadline:
            if during_quit == "eof_after_warning" and runtime.server.should_exit:
                return
            await asyncio.sleep(0.01)
        raise RuntimeError("Injected listener failure")

    def emit(event, **fields):
        original_emit(event, **fields)
        if event == "ready":
            context = runtime.manager.update_context({"mode": "simulate", "context_generation": 0})
            runtime.manager.start_monitor({
                "context_generation": context["context_generation"],
                "csv_output": {"pc_output_dir": str(tmp_path), "filename": "monitor.csv"},
            })
            deadline = monotonic() + 5
            while monotonic() < deadline:
                snapshot = runtime.manager.monitor_snapshot()
                if snapshot.get("csv_artifact", {}).get("rows_written", 0) >= 1:
                    break
                sleep(0.01)
            else:
                raise AssertionError("SIM Monitor did not write a sample.")
            if not during_quit:
                fail_listener.set()
        elif event == "shutdown_incomplete" and after_warning:
            if during_quit == "after_warning":
                fail_listener.set()
            elif during_quit == "eof_after_warning":
                commands_ready.put("eof")
            else:
                commands_ready.put("shutdown")

    original_shutdown = runtime.manager.shutdown

    def shutdown(*args, **kwargs):
        nonlocal owned_attempts
        if after_warning and kwargs.get("keep_open", True):
            owned_attempts += 1
            if owned_attempts == 1 and not close_failed:
                # Pure timeout is not a consumed typed cleanup fault.
                return False
            if owned_attempts == 2:
                result = original_shutdown(*args, **kwargs)
                fail_listener.set()
                return result
            return original_shutdown(*args, **kwargs)
        if during_quit and kwargs.get("keep_open", True):
            # Inject listener exit during the owned attempt, before it times
            # out. The real terminal drain still owns the active SIM Monitor.
            fail_listener.set()
            deadline = monotonic() + 5
            while sock.fileno() >= 0 and monotonic() < deadline:
                sleep(0.01)
            assert sock.fileno() < 0
            if during_quit == "timeout":
                return False
            # Exercise the real owned drain after listener exit as well. A
            # consumed close fault must survive the terminal drain.
        return original_shutdown(*args, **kwargs)

    monkeypatch.setattr(runtime.manager, "shutdown", shutdown)
    monkeypatch.setattr(runtime.server, "main_loop", fail_main_loop)
    monkeypatch.setattr(host, "bind_local_socket", lambda port: sock)
    monkeypatch.setattr(host, "create_runtime", lambda bound: runtime)
    monkeypatch.setattr(host, "emit", emit)
    monkeypatch.setattr(host, "sys", SimpleNamespace(
        stdin=SimpleNamespace(fileno=lambda: 0), stderr=sys.stderr))
    def read_commands(fd, commands):
        if during_quit:
            commands.put("shutdown")
        if after_warning and during_quit != "after_warning":
            commands.put(commands_ready.get(timeout=8))

    monkeypatch.setattr(host, "read_commands", read_commands)
    try:
        expected_failure = close_failed and during_quit != "retry_after_warning"
        clean_eof = during_quit == "eof_after_warning" and not close_failed
        assert host.main() == (0 if clean_eof else 1)
        events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        expected = ["ready"] + (["shutdown_incomplete"] if after_warning else [])
        if not clean_eof:
            expected += ["error", "error"]
        assert [event["event"] for event in events] == expected
        if not clean_eof:
            if during_quit != "eof_after_warning":
                assert "Listener error: RuntimeError: Injected listener failure" in events[-1]["message"]
            assert ("Terminal drain completed." in events[-1]["message"]) is not expected_failure
            assert ("Terminal drain failed:" in events[-1]["message"]) is expected_failure
        if during_quit == "timeout" or (during_quit == "completed_drain" and close_failed):
            assert "WebUI listener exited during shutdown" in events[1]["message"]
        elif during_quit == "completed_drain":
            assert "Owned WebUI failed during shutdown" in events[1]["message"]
        assert runtime.server.shutdown_drained
        assert runtime.server.shutdown_incomplete is expected_failure
        if expected_failure:
            assert "Monitor CSV close failed" in events[-1]["message"]
        assert not runtime.manager.monitor_snapshot()["active"]
        assert runtime.manager.monitor_snapshot()["csv_artifact"]["status"] == (
            "incomplete" if close_failed else "complete")
        (tmp_path / "monitor.csv").rename(tmp_path / "closed.csv")
    finally:
        fail_listener.set()
        if runtime.manager.monitor_snapshot()["active"]:
            runtime.manager.shutdown_for_exit()
        sock.close()
