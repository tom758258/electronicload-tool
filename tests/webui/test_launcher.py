"""Loopback bind, launcher controls and server ownership; no physical VISA."""

from threading import Thread
from time import monotonic, sleep

import pytest

from electronicload_tool_webui.launcher import bind_port
from electronicload_tool_webui.server import DEFAULT_PORT, bind_local_socket, create_runtime


def test_default_and_port_conflict():
    assert DEFAULT_PORT == 8450
    with bind_local_socket(0) as occupied:
        port = occupied.getsockname()[1]
        with pytest.raises(OSError):
            bind_port(port, automatic=False)
        if port < 65535:
            with bind_port(port, automatic=True) as available:
                assert available.getsockname()[1] != port


@pytest.mark.parametrize("start,last,available", [
    (8450, 8549, 8450),
    (8450, 8549, 8549),
    (8450, 8549, None),
    (65534, 65535, None),
])
def test_automatic_port_range(monkeypatch, start, last, available):
    import errno
    from unittest.mock import sentinel

    from electronicload_tool_webui import launcher

    attempts = []

    def bind(port):
        attempts.append(port)
        if port == available:
            return sentinel.socket
        # Both conflicts and access-denied binds are retryable.
        raise OSError(errno.EADDRINUSE if port % 2 else errno.EACCES, "unavailable")

    monkeypatch.setattr(launcher, "bind_local_socket", bind)
    if available is None:
        with pytest.raises(OSError, match=rf"{start}\.\.{last}"):
            launcher.bind_port(start, automatic=True)
    else:
        assert launcher.bind_port(start, automatic=True) is sentinel.socket
    assert attempts == list(range(start, (available if available is not None else last) + 1))


def test_launcher_port_fallback_and_manual_retry(monkeypatch):
    import errno
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock

    from electronicload_tool_webui import launcher

    class Variable:
        def __init__(self, *, value):
            self.value = value
            self.callbacks = []

        def get(self):
            return self.value

        def set(self, value):
            self.value = value
            for callback in self.callbacks:
                callback()

        def trace_add(self, _mode, callback):
            self.callbacks.append(callback)

    dialog = Mock()
    root = Mock()
    widgets = {name: Mock(side_effect=lambda *args, **kwargs: Mock())
               for name in ("Frame", "Label", "Entry", "Checkbutton", "Button")}
    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(
        **widgets, BooleanVar=Variable, StringVar=Variable,
        messagebox=SimpleNamespace(showerror=dialog), TclError=RuntimeError,
    ))
    monkeypatch.setattr(launcher, "_apply_window_icon", lambda _root: None)
    app = launcher.Launcher(root, DEFAULT_PORT, automatic=True)
    attempts = []
    sock = Mock()
    failure = OSError(errno.EADDRINUSE, "occupied")

    def bind(port):
        attempts.append(port)
        if failure is not None:
            raise failure
        return sock

    runtime = SimpleNamespace(port=9000)
    create = Mock(return_value=runtime)
    monkeypatch.setattr(launcher, "bind_local_socket", bind)
    monkeypatch.setattr(launcher, "create_runtime", create)
    monkeypatch.setattr(launcher, "Thread", Mock())

    def expect_fallback(title, detail):
        assert dialog.call_args.args[0] == title
        assert detail in dialog.call_args.args[1]
        assert dialog.call_args.kwargs["parent"] is root
        assert app.status.get() == dialog.call_args.args[1]
        app.status_label.configure.assert_called_with(wraplength=350 if title == "Start failed" else 0)
        assert not app.automatic.get()
        app.port_entry.configure.assert_called_with(state="normal")
        app.start_button.configure.assert_called_with(state="normal")
        app.quit_button.configure.assert_called_with(state="normal")
        root.deiconify.assert_called()
        root.lift.assert_called()

    app.start(automatic=True)
    assert attempts == list(range(8450, 8550))
    expect_fallback("No available port", "8450..8549")
    create.assert_not_called()

    # Invalid input must never bind a socket, and the URL must not be misleading.
    attempts.clear()
    for value in ("", "abc", "0", "-1", "65536"):
        app.port.set(value)
        assert app.url.get() == "http://127.0.0.1:"
        app.start()
        expect_fallback("Invalid port", "Port must be")
    assert attempts == []
    create.assert_not_called()

    app.port.set("8500")
    assert app.url.get() == "http://127.0.0.1:8500"
    app.start()
    assert attempts == [8500]
    expect_fallback("Port unavailable", "8500 is already in use")

    failure = OSError(errno.EACCES, "denied")
    app.port.set("8501")
    app.start()
    assert attempts == [8500, 8501]
    expect_fallback("Port unavailable", "8501 was denied")

    # Selecting the default again is still an explicit single-port attempt.
    app.automatic.set(True)
    app.update_port()
    assert app.port.get() == str(DEFAULT_PORT)
    app.port_entry.configure.assert_called_with(state="disabled")
    app.start()
    assert attempts[-1:] == [DEFAULT_PORT]
    assert len(attempts) == 3
    expect_fallback("Port unavailable", "8450 was denied")

    failure = OSError(errno.ENETDOWN, "network unavailable")
    app.start(automatic=True)
    assert len(attempts) == 4
    expect_fallback("Start failed", "network unavailable")

    # A failure after the bind is not a port conflict and releases the socket.
    failure = None
    app.port.set("9000")
    detail = "runtime setup failed: " + "nested-directory/" * 16 + "file"
    create.side_effect = OSError(errno.EADDRINUSE, detail)
    app.start()
    expect_fallback("Start failed", detail)
    sock.close.assert_called_once()
    assert app.runtime is None
    create.side_effect = None
    app.start()
    assert app.runtime is runtime
    assert app.url.get() == "http://127.0.0.1:9000"
    app.show_running()
    app.config_frame.grid_remove.assert_called_once()
    app.start_button.grid_remove.assert_called_once()
    assert app.status.get() == "Running at http://127.0.0.1:9000"
    app.status_label.configure.assert_called_with(wraplength=0)
    app.status.set("Shutdown incomplete: long recovery evidence")
    app.status_label.configure.assert_called_with(wraplength=350)


@pytest.mark.parametrize("cleanup_failed", [False, True])
def test_readiness_and_shutdown(monkeypatch, cleanup_failed):
    from threading import Event

    from electronicload_tool_core.errors import LoadError
    from electronicload_tool_webui import commands

    with bind_local_socket(0) as sock:
        runtime = create_runtime(sock)
        thread = Thread(target=runtime.run)
        thread.start()
        try:
            deadline = monotonic() + 5
            while not runtime.ready() and monotonic() < deadline:
                sleep(0.02)
            assert runtime.ready()
            instance_id = runtime.instance_id
            runtime.instance_id = "not-the-owned-server"
            assert not runtime.ready()
            runtime.instance_id = instance_id
            context = runtime.manager.update_context({"mode": "simulate", "context_generation": 0})
            if cleanup_failed:
                entered = Event()

                def execute(command, snapshot, simulator, parameters, *, trace_args, cancel):
                    assert command == "trace-start"
                    entered.set()
                    assert cancel.wait(3)
                    raise LoadError("trace_cancel_feed_unconfirmed", "Feed active.", 3,
                                    feed="NEXT", feed_stop_unconfirmed=True)

                monkeypatch.setattr(commands, "execute", execute)
                job = runtime.manager.submit({"command": "trace-start", "parameters": {},
                    "runtime": {"mode": "simulate", "backend": "system",
                                "planning_model_id": context["planning_model_id"],
                                "context_generation": context["context_generation"]}})
                assert entered.wait(1)
            else:
                runtime.manager.start_monitor({"context_generation": context["context_generation"]})
        finally:
            # Direct Uvicorn shutdown must drain before waiting for clients.
            runtime.server.should_exit = True
            thread.join(5)
        assert not thread.is_alive()
        assert runtime.server.shutdown_incomplete is cleanup_failed
        assert runtime.server.shutdown_drained
        terminal_error = runtime.server.shutdown_error
        assert ("TRACE" in terminal_error) if cleanup_failed else terminal_error is None
        assert runtime.server.finish_owned_drain() is not cleanup_failed
        assert runtime.server.shutdown_error == terminal_error
        assert not runtime.manager.monitor_snapshot()["active"]
        if cleanup_failed:
            assert runtime.manager.get(job["job_id"])["status"] == "failed"
            assert runtime.manager.context()["trace_safety"]["state"] == "restricted_recovery"
        else:
            assert runtime.manager.shutdown()


def test_launcher_auto_start_and_explicit_default_port(monkeypatch):
    import sys
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    starts = []
    pending = []
    hidden = []
    root = SimpleNamespace(after=lambda delay, callback: pending.append(callback),
                           withdraw=lambda: hidden.append(True),
                           mainloop=lambda: pending.pop(0)())
    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(Tk=lambda: root))

    def create(root_arg, port, *, automatic):
        assert root_arg is root
        assert len(hidden) == len(starts) + 1
        return SimpleNamespace(start=lambda *, automatic: starts.append((port, automatic)))

    monkeypatch.setattr(launcher, "Launcher", create)
    assert launcher.main([]) == 0
    assert launcher.main(["--port", str(DEFAULT_PORT)]) == 0
    assert launcher.main(["--port", "8460"]) == 0
    assert starts == [(DEFAULT_PORT, True), (DEFAULT_PORT, False), (8460, False)]
    assert len(hidden) == 3


def test_failed_startup_cleans_owned_server_before_retry(monkeypatch):
    from queue import Queue
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    calls = []
    instance = launcher.Launcher.__new__(launcher.Launcher)
    instance.pending_shutdown_failure = None
    runtime = SimpleNamespace(url="http://127.0.0.1:8450")
    instance.runtime = runtime
    instance.thread = SimpleNamespace(is_alive=lambda: True)
    instance.closing = False
    instance.shutdown_incomplete = False
    instance.starting = True
    instance.retry_after_stop = False
    instance.startup_error = ""
    instance.messages = Queue()
    instance.root = SimpleNamespace(after=lambda *args: None,
                                    deiconify=lambda: calls.append("visible"),
                                    destroy=lambda: calls.append("destroy"))
    instance.lock_controls = lambda locked: None
    instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
    instance.status = SimpleNamespace(set=lambda message: None)
    instance.show_fallback = lambda message: calls.append("fallback")
    instance.show_running = lambda: calls.append("running")
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: calls.append("browser"))

    def stop(runtime_arg, thread):
        assert runtime_arg is runtime
        calls.append("drain")
        instance.messages.put(("stopped", runtime))

    instance.stop = stop
    monkeypatch.setattr(launcher, "Thread", lambda target, args, **kwargs:
                        SimpleNamespace(start=lambda: target(*args)))
    instance.messages.put(("startup_failed", runtime))
    instance.messages.put(("ready", runtime))  # Late readiness cannot open the browser.
    instance.process_messages()
    assert calls == ["visible", "drain", "fallback"]
    assert instance.runtime is None and instance.thread is None
    assert not instance.closing



@pytest.mark.parametrize("cleanup_failed", [False, True])
def test_shutdown_incomplete_keeps_quit_retry_and_ignores_late_server_events(monkeypatch, cleanup_failed):
    from queue import Queue
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher
    from electronicload_tool_webui.jobs import ShutdownIncomplete

    calls = []
    attempts = []

    def shutdown(timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            if cleanup_failed:
                raise ShutdownIncomplete("TRACE cleanup unconfirmed")
            return False
        calls.append("drain")
        return True

    instance = launcher.Launcher.__new__(launcher.Launcher)
    instance.pending_shutdown_failure = None
    runtime = SimpleNamespace(url="http://127.0.0.1:8450",
                              manager=SimpleNamespace(shutdown=shutdown),
                              server=SimpleNamespace(should_exit=False, shutdown_incomplete=False))
    instance.runtime = runtime
    instance.server_error = None
    instance.thread = SimpleNamespace(join=lambda: None,
                                      is_alive=lambda: not runtime.server.should_exit)
    instance.closing = True
    instance.shutdown_incomplete = False
    instance.starting = False
    instance.retry_after_stop = False
    instance.startup_error = ""
    instance.messages = Queue()
    instance.root = SimpleNamespace(after=lambda *args: None, deiconify=lambda: None, destroy=lambda: calls.append("destroy"))
    instance.lock_controls = lambda locked: None
    instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
    instance.status = SimpleNamespace(set=lambda message: calls.append(message))

    monkeypatch.setattr(launcher, "Thread", lambda target, args, **kwargs:
                        SimpleNamespace(start=lambda: target(*args)))
    instance.stop(runtime, instance.thread)
    instance.messages.put(("server_exited", runtime))
    instance.process_messages()
    expected = "TRACE cleanup unconfirmed" if cleanup_failed else "Active job has not finished."
    assert calls == ["Shutdown incomplete: " + expected]
    assert instance.runtime is runtime and instance.shutdown_incomplete
    assert not runtime.server.should_exit
    instance.quit()
    instance.process_messages()
    assert calls[-2:] == ["drain", "destroy"]
    assert instance.runtime is None and runtime.server.should_exit


def test_incomplete_quit_rechecks_listener_after_early_exit_notification(monkeypatch):
    from queue import Queue
    from threading import Event
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    notified, release = Event(), Event()
    events, drains = [], []

    class ExitQueue(Queue):
        def put(self, item):
            super().put(item)
            if item[0] == "server_exited":
                notified.set()
                assert release.wait(3)

    def run():
        raise RuntimeError("Injected listener fault")

    def finish():
        drains.append("terminal")
        return True

    server = SimpleNamespace(should_exit=False, shutdown_incomplete=False, started=True,
                             finish_owned_drain=finish)
    runtime = SimpleNamespace(server=server, run=run,
                              manager=SimpleNamespace(shutdown=lambda timeout: False))
    instance = launcher.Launcher.__new__(launcher.Launcher)
    instance.pending_shutdown_failure = None
    instance.runtime = runtime
    instance.server_error = None
    instance.closing = False
    instance.shutdown_incomplete = True
    instance.starting = False
    instance.retry_after_stop = False
    instance.startup_error = ""
    instance.messages = ExitQueue()
    instance.root = SimpleNamespace(after=lambda *args: None, deiconify=lambda: None)
    instance.status = SimpleNamespace(set=events.append)
    instance.lock_controls = lambda locked: None
    instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
    instance.thread = Thread(target=instance.run_server, args=(runtime,))
    sender = instance.thread
    monkeypatch.setattr(launcher, "Thread", lambda target, args, **kwargs:
                        SimpleNamespace(start=lambda: target(*args)))
    sender.start()
    try:
        assert notified.wait(3) and sender.is_alive()
        instance.process_messages()
        assert not drains
    finally:
        release.set()
        sender.join(3)
    assert not sender.is_alive()
    instance.process_messages()
    instance.process_messages()
    assert drains == ["terminal"]
    assert instance.runtime is None and instance.thread is None
    assert events[-1].startswith("WebUI exited:")
    assert "Terminal drain completed." in events[-1]
    assert "Input OFF is not confirmed" in events[-1]
    instance.process_messages()
    assert drains == ["terminal"]


@pytest.mark.parametrize("outcome", ["clean", "exception", "cleanup_fault", "startup_exception",
                                     "dead_drain_fault", "dead_drain_timeout",
                                     "dead_drain_timeout_clean"])
def test_launcher_terminal_result_controls_window_exit(outcome):
    from queue import Queue
    from threading import Event
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    instance = launcher.Launcher.__new__(launcher.Launcher)
    instance.pending_shutdown_failure = None
    release = Event()
    events = []
    server = SimpleNamespace(should_exit=False, shutdown_incomplete=False,
                             started=outcome != "startup_exception")

    def run():
        assert release.wait(3)
        if outcome in {"exception", "startup_exception", "dead_drain_fault", "dead_drain_timeout",
                       "dead_drain_timeout_clean"}:
            raise RuntimeError("Injected terminal fault")
        server.shutdown_incomplete = outcome == "cleanup_fault"

    def drain(timeout):
        release.set()
        if outcome == "dead_drain_fault":
            from electronicload_tool_webui.jobs import ShutdownIncomplete
            raise ShutdownIncomplete("TRACE cleanup unconfirmed")
        return not outcome.startswith("dead_drain_timeout")

    terminal_drains = []

    def finish_owned_drain():
        if not outcome.startswith("dead_drain_"):
            return not server.shutdown_incomplete
        terminal_drains.append(True)
        server.shutdown_error = (None if outcome == "dead_drain_timeout_clean"
                                 else "Monitor CSV close failed.")
        return server.shutdown_error is None

    server.shutdown_error = None
    server.finish_owned_drain = finish_owned_drain
    runtime = SimpleNamespace(server=server, run=run, manager=SimpleNamespace(shutdown=drain))
    instance.runtime = runtime
    instance.server_error = None
    instance.messages = Queue()
    instance.closing = True
    instance.shutdown_incomplete = False
    instance.retry_after_stop = outcome == "startup_exception"
    instance.startup_error = "Startup failed"
    instance.root = SimpleNamespace(after=lambda *args: None, deiconify=lambda: None, destroy=lambda: events.append("destroy"))
    instance.status = SimpleNamespace(set=events.append)
    instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
    instance.show_fallback = lambda message: events.append("fallback: " + message)
    instance.thread = Thread(target=instance.run_server, args=(runtime,))
    instance.thread.start()
    if outcome.startswith("dead_drain_"):
        release.set()
        instance.thread.join(3)
        assert not instance.thread.is_alive()
    instance.stop(runtime, instance.thread)
    instance.process_messages()
    assert terminal_drains == ([True] if outcome.startswith("dead_drain_") else [])
    assert instance.runtime is None and instance.thread is None
    if outcome == "clean":
        assert events == ["destroy"]
    else:
        assert "destroy" not in events
        assert events[0].startswith("WebUI exited:")
        assert "Initial shutdown issue:" in events[0]
        if outcome == "startup_exception":
            assert events[1].startswith("fallback:")
        elif outcome == "exception" or outcome.startswith("dead_drain_"):
            assert "Input OFF is not confirmed" in events[0]
            if outcome.startswith("dead_drain_"):
                assert "listener has exited" in events[0]
                assert ("Monitor CSV close failed" in events[0]) == (
                    outcome != "dead_drain_timeout_clean")
                assert ("Terminal drain completed." in events[0]) == (
                    outcome == "dead_drain_timeout_clean")
                assert "Listener error: RuntimeError: Injected terminal fault" in events[0]
        instance.quit()
        assert events[-1] == "destroy"


@pytest.mark.parametrize("close_failed", [False, True])
@pytest.mark.parametrize("listener_exit", ["before", "during", "queued", "shown", "retry"])
def test_dead_listener_drain_retains_monitor_close_result(monkeypatch, tmp_path, close_failed, listener_exit):
    from pathlib import Path
    from queue import Queue
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    target = (tmp_path / "monitor.csv").resolve()
    real_open = Path.open

    class CloseFailure:
        def __init__(self, file):
            self.file = file

        def __getattr__(self, name):
            return getattr(self.file, name)

        def close(self):
            self.file.close()
            raise OSError("injected Monitor close failure")

    def open_file(path, *args, **kwargs):
        file = real_open(path, *args, **kwargs)
        if close_failed and path == target and args and args[0] == "x":
            return CloseFailure(file)
        return file

    monkeypatch.setattr(Path, "open", open_file)
    with bind_local_socket(0) as sock:
        runtime = create_runtime(sock)
        context = runtime.manager.update_context({"mode": "simulate", "context_generation": 0})
        runtime.manager.start_monitor({
            "context_generation": context["context_generation"],
            "csv_output": {"pc_output_dir": str(tmp_path), "filename": target.name},
        })
        instance = launcher.Launcher.__new__(launcher.Launcher)
        instance.pending_shutdown_failure = None
        instance.messages = Queue()
        instance.server_error = RuntimeError("Listener failed") if listener_exit == "before" else None
        alive = listener_exit != "before"
        first_shutdown = runtime.manager.shutdown
        owned_attempts = 0

        def shutdown(*args, **kwargs):
            nonlocal alive, owned_attempts
            if kwargs.get("keep_open", True):
                owned_attempts += 1
            try:
                if listener_exit == "retry" and owned_attempts == 1 and not close_failed:
                    return False
                return first_shutdown(*args, **kwargs)
            finally:
                if kwargs.get("keep_open", True) and (
                        listener_exit == "during" or (listener_exit == "retry" and owned_attempts == 2)):
                    alive = False
                    instance.server_error = RuntimeError("Listener failed")

        monkeypatch.setattr(runtime.manager, "shutdown", shutdown)
        thread = SimpleNamespace(is_alive=lambda: alive, join=lambda: None)
        try:
            deadline = monotonic() + 5
            while monotonic() < deadline:
                snapshot = runtime.manager.monitor_snapshot()
                if snapshot.get("csv_artifact", {}).get("rows_written", 0) >= 1:
                    break
                sleep(0.02)
            else:
                pytest.fail("SIM Monitor did not write a sample")
            if listener_exit in {"queued", "shown", "retry"}:
                # A successful close is not recoverable; use a timeout
                # to exercise the same automatic terminal path without a fault.
                if not close_failed and listener_exit != "retry":
                    monkeypatch.setattr(runtime.manager, "shutdown",
                                        lambda *args, **kwargs: False if kwargs.get("keep_open", True)
                                        else first_shutdown(*args, **kwargs))
                events = []
                instance.runtime = runtime
                instance.thread = thread
                instance.closing = True
                instance.shutdown_incomplete = False
                instance.starting = False
                instance.retry_after_stop = False
                instance.startup_error = ""
                instance.root = SimpleNamespace(after=lambda *args: None, deiconify=lambda: None)
                instance.status = SimpleNamespace(set=events.append)
                instance.lock_controls = lambda locked: None
                instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
                monkeypatch.setattr(launcher, "Thread", lambda target, args, **kwargs:
                                    SimpleNamespace(start=lambda: target(*args)))
                instance.stop(runtime, thread)
                if listener_exit in {"shown", "retry"}:
                    instance.process_messages()
                    assert events[-1].startswith("Shutdown incomplete:")
                if listener_exit == "retry":
                    instance.quit()
                else:
                    alive = False
                    instance.server_error = RuntimeError("Listener failed")
                    instance.messages.put(("server_exited", runtime))
                instance.process_messages()
                instance.process_messages()
                assert instance.runtime is None and instance.thread is None
                message = events[-1]
                assert message.startswith("WebUI exited:")
            else:
                instance.stop(runtime, thread)
                kind, (_, message) = instance.messages.get_nowait()
                assert kind == "shutdown_terminal"
            assert "Listener error: RuntimeError: Listener failed" in message
            assert "Input OFF is not confirmed" in message
            expected_failure = close_failed and listener_exit != "retry"
            assert ("Terminal drain completed." in message) is not expected_failure
            assert ("Terminal drain failed: " in message) is expected_failure
            assert ("Monitor CSV close failed" in message) is expected_failure
            assert runtime.server.shutdown_incomplete is expected_failure
            assert not runtime.manager.monitor_snapshot()["active"]
            assert runtime.manager.monitor_snapshot()["csv_artifact"]["status"] == (
                "incomplete" if close_failed else "complete")
            target.rename(tmp_path / "closed.csv")
        finally:
            if runtime.manager.monitor_snapshot()["active"]:
                runtime.manager.shutdown_for_exit()


@pytest.mark.parametrize("mode", ["source", "frozen", "missing", "tk_error", "other_platform"])
def test_launcher_window_icon(monkeypatch, tmp_path, mode):
    import sys
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    class FakeTclError(Exception):
        pass

    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(TclError=FakeTclError))
    monkeypatch.setattr(launcher.sys, "platform", "linux" if mode == "other_platform" else "win32")
    module = tmp_path / ("_internal" if mode == "frozen" else "src") / "electronicload_tool_webui" / "launcher.py"
    monkeypatch.setattr(launcher, "__file__", str(module))
    asset = (module.with_name("assets") if mode == "frozen" else tmp_path / "desktop" / "assets") / "electronicload-icon.ico"
    if mode != "missing":
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"icon fixture")
    calls = []

    def iconbitmap(*, default):
        calls.append(default)
        if mode == "tk_error":
            raise FakeTclError("Invalid icon")

    launcher._apply_window_icon(SimpleNamespace(iconbitmap=iconbitmap))
    assert calls == ([] if mode in {"missing", "other_platform"} else [str(asset)])
