"""Real loopback bind and server ownership; no Tk window or physical VISA."""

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


def test_readiness_and_shutdown():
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
            runtime.manager.start_monitor({"context_generation": context["context_generation"]})
        finally:
            # Direct Uvicorn shutdown must stop a monitor before waiting for clients.
            runtime.server.should_exit = True
            thread.join(5)
            assert runtime.manager.shutdown()
        assert not thread.is_alive()
        assert not runtime.manager.monitor_snapshot()["active"]


def test_launcher_auto_start_and_explicit_default_port(monkeypatch):
    import sys
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    starts = []
    pending = []
    root = SimpleNamespace(after=lambda delay, callback: pending.append(callback),
                           mainloop=lambda: pending.pop(0)())
    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(Tk=lambda: root))

    def create(root_arg, port, *, automatic):
        assert root_arg is root
        return SimpleNamespace(start=lambda: starts.append((port, automatic)))

    monkeypatch.setattr(launcher, "Launcher", create)
    assert launcher.main([]) == 0
    assert launcher.main(["--port", str(DEFAULT_PORT)]) == 0
    assert launcher.main(["--port", "8460"]) == 0
    assert starts == [(DEFAULT_PORT, True), (DEFAULT_PORT, False), (8460, False)]


def test_failed_startup_cleans_owned_server_before_retry(monkeypatch):
    from queue import Queue
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    calls = []
    instance = launcher.Launcher.__new__(launcher.Launcher)
    runtime = SimpleNamespace(url="http://127.0.0.1:8450")
    instance.runtime = runtime
    instance.thread = SimpleNamespace(is_alive=lambda: True)
    instance.closing = False
    instance.shutdown_incomplete = False
    instance.starting = True
    instance.retry_after_stop = False
    instance.startup_error = ""
    instance.messages = Queue()
    instance.root = SimpleNamespace(after=lambda *args: None, destroy=lambda: calls.append("destroy"))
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
    assert calls == ["drain", "fallback"]
    assert instance.runtime is None and instance.thread is None
    assert not instance.closing



def test_shutdown_timeout_keeps_quit_retry_and_ignores_late_server_events(monkeypatch):
    from queue import Queue
    from types import SimpleNamespace

    from electronicload_tool_webui import launcher

    calls = []
    instance = launcher.Launcher.__new__(launcher.Launcher)
    runtime = SimpleNamespace(url="http://127.0.0.1:8450")
    instance.runtime = runtime
    instance.thread = SimpleNamespace(is_alive=lambda: True)
    instance.closing = True
    instance.shutdown_incomplete = False
    instance.starting = False
    instance.retry_after_stop = False
    instance.startup_error = ""
    instance.messages = Queue()
    instance.root = SimpleNamespace(after=lambda *args: None, destroy=lambda: calls.append("destroy"))
    instance.lock_controls = lambda locked: None
    instance.quit_button = SimpleNamespace(configure=lambda **kwargs: None)
    instance.status = SimpleNamespace(set=lambda message: calls.append(message))

    def stop(runtime_arg, thread):
        assert runtime_arg is runtime
        calls.append("drain")
        instance.messages.put(("stopped", runtime))

    instance.stop = stop
    monkeypatch.setattr(launcher, "Thread", lambda target, args, **kwargs:
                        SimpleNamespace(start=lambda: target(*args)))
    instance.messages.put(("shutdown_failed", (runtime, "timeout")))
    instance.messages.put(("server_exited", runtime))
    instance.process_messages()
    assert calls == ["Shutdown incomplete: timeout"]
    assert instance.runtime is runtime and instance.shutdown_incomplete
    instance.quit()
    instance.process_messages()
    assert calls[-2:] == ["drain", "destroy"]
    assert instance.runtime is None
