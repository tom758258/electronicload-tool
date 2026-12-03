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
def test_shutdown_incomplete_keeps_runtime_and_can_retry(failure, capsys):
    attempts = []

    def drain(timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            if failure == "cleanup":
                raise ShutdownIncomplete("Input OFF unconfirmed")
            return False
        return True

    server = SimpleNamespace(should_exit=False, shutdown_incomplete=False)
    runtime = SimpleNamespace(manager=SimpleNamespace(shutdown=drain), server=server)
    thread = SimpleNamespace(join=lambda: None, is_alive=lambda: not server.should_exit)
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
