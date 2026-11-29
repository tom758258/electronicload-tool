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
        finally:
            assert runtime.manager.shutdown()
            runtime.server.should_exit = True
            thread.join(5)
        assert not thread.is_alive()
