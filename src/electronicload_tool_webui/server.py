"""Standalone numeric-loopback server and shared launcher runtime."""

import argparse
import asyncio
from dataclasses import dataclass
import json
import socket
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

from . import __version__

HOST = "127.0.0.1"
DEFAULT_PORT = 8450
SERVICE = "electronicload-tool-webui"


def parse_port(value):
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError("Port must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535.")
    return port


def bind_local_socket(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((HOST, port))
        return sock
    except BaseException:
        sock.close()
        raise


@dataclass
class Runtime:
    socket: socket.socket
    server: object
    manager: object
    instance_id: str
    port: int

    @property
    def url(self):
        return f"http://{HOST}:{self.port}"

    def run(self):
        try:
            self.server.run(sockets=[self.socket])
        finally:
            self.socket.close()

    def ready(self):
        if not self.server.started:
            return False
        try:
            opener = build_opener(ProxyHandler({}))
            with opener.open(self.url + "/api/health", timeout=0.3) as response:
                payload = json.loads(response.read(4096))
            return (isinstance(payload, dict) and payload.get("status") == "ok"
                    and payload.get("package") == SERVICE
                    and payload.get("instance_id") == self.instance_id)
        except (OSError, ValueError):
            return False


def create_runtime(sock):
    try:
        import uvicorn
        from .app import create_app
    except ImportError as exc:
        raise RuntimeError('Install WebUI dependencies: pip install "electronicload-tool[webui]"') from exc
    port = sock.getsockname()[1]
    instance_id = uuid4().hex
    app = create_app(port, instance_id=instance_id)
    config = uvicorn.Config(app, host=HOST, port=port, access_log=False,
                            proxy_headers=False, lifespan="on", ws="none")
    class OwnedServer(uvicorn.Server):
        shutdown_incomplete = False
        shutdown_drained = False
        shutdown_error = None

        def finish_owned_drain(self, *, prior_failure=None):
            # Called on the server's exit path or by its owner after join.
            # Cache the terminal result; never retry completed cleanup.
            if not self.shutdown_drained:
                self.shutdown_incomplete = not app.state.jobs.shutdown_for_exit(
                    on_failure=self.record_shutdown_error)
                self.shutdown_drained = True
            # An owned Quit can report and consume a drain fault just as the
            # listener exits. Retain that fault in the terminal result.
            if prior_failure:
                prior = str(prior_failure)
                if not self.shutdown_error:
                    self.shutdown_error = prior
                elif prior not in self.shutdown_error:
                    self.shutdown_error = f"{prior} {self.shutdown_error}"
                self.shutdown_incomplete = True
            return not self.shutdown_incomplete

        def record_shutdown_error(self, message):
            self.shutdown_error = message

        async def shutdown(self, sockets=None):
            # Close monitor streams and drain I/O before Uvicorn waits for clients.
            # Once Uvicorn is already exiting, report a terminal cleanup fault
            # without retrying instrument operations or claiming a successful exit.
            await asyncio.to_thread(self.finish_owned_drain)
            await super().shutdown(sockets=sockets)

    return Runtime(sock, OwnedServer(config), app.state.jobs, instance_id, port)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Electronic Load Tool WebUI server")
    parser.add_argument("--version", action="version", version=f"{SERVICE} {__version__}")
    parser.add_argument("--port", type=parse_port, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        with bind_local_socket(args.port) as sock:
            runtime = create_runtime(sock)
            try:
                runtime.run()
            finally:
                # The standalone server is also its own owner if run exits
                # before Uvicorn's shutdown (for example a main-loop error).
                runtime.server.finish_owned_drain()
            return 0 if runtime.server.started and not runtime.server.shutdown_incomplete else 1
    except (OSError, RuntimeError) as exc:
        parser.exit(1, f"Cannot start WebUI: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
