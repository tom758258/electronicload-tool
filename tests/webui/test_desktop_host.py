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


def test_shutdown_waits_for_server_after_owned_work_drains(capsys):
    from threading import Event

    entered, release, waiting = Event(), Event(), Event()
    server = SimpleNamespace(should_exit=False, shutdown_incomplete=False)
    runtime = SimpleNamespace(manager=SimpleNamespace(shutdown=lambda timeout: True), server=server)

    def serve():
        entered.set()
        assert release.wait(3)

    thread = Thread(target=serve)
    thread.start()
    assert entered.wait(1)

    def join():
        waiting.set()
        thread.join()

    outcomes = []
    shutdown = Thread(target=lambda: outcomes.append(host.request_shutdown(
        runtime, SimpleNamespace(join=join))))
    shutdown.start()
    try:
        assert waiting.wait(1)
        assert server.should_exit and shutdown.is_alive()
        assert not capsys.readouterr().out
    finally:
        release.set()
        shutdown.join(3)
        thread.join(3)
    assert outcomes == [True]
    assert not shutdown.is_alive()
