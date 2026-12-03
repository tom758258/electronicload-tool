"""Private Electron host using the same runtime and cleanup as the Tk launcher."""

import json
import os
from queue import Empty, Queue
import sys
from threading import Thread
from time import monotonic, sleep

from .jobs import ShutdownIncomplete
from .launcher import JOB_SHUTDOWN_TIMEOUT, STARTUP_TIMEOUT
from .server import bind_local_socket, create_runtime


def emit(event, **fields):
    # A closed parent pipe must not interrupt the owned server's cleanup.
    try:
        print(json.dumps({"event": event, **fields}, ensure_ascii=True), flush=True)
    except (BrokenPipeError, OSError):
        pass


def read_commands(fd, commands):
    """Read a private bounded JSONL pipe without a buffered stdin shutdown lock."""
    buffer = b""
    discarding = False
    try:
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not discarding and len(line) <= 4096:
                    try:
                        if json.loads(line) == {"command": "shutdown"}:
                            commands.put("shutdown")
                    except (ValueError, UnicodeError, RecursionError):
                        pass
                discarding = False
            if len(buffer) > 4096:
                discarding = True
                buffer = b""
    except OSError:
        pass
    finally:
        commands.put("eof")


def request_shutdown(runtime, thread, *, record_failure=None):
    """A failed owned shutdown must leave the server available for recovery."""
    try:
        if not runtime.manager.shutdown(JOB_SHUTDOWN_TIMEOUT):
            raise TimeoutError("Active job or monitor has not finished.")
    except Exception as exc:
        if record_failure is not None and isinstance(exc, ShutdownIncomplete):
            record_failure(str(exc))
        # A listener can exit while the owned drain waits. Runtime.run closes
        # the socket before the server thread returns; neither state permits
        # HTTP Recovery. The outer owner completes the terminal drain.
        if (runtime.server.should_exit or not thread.is_alive()
                or runtime.socket.fileno() < 0):
            raise RuntimeError(f"WebUI listener exited during shutdown: {exc}") from exc
        emit("shutdown_incomplete", message=str(exc))
        return False
    # Owned work has drained. Once server exit starts, outstanding HTTP
    # requests (including native Folder Picker) must finish. Keep Quit
    # pending until the actual terminal result, not a recoverable failure.
    if record_failure is not None:
        record_failure(None)
    runtime.server.should_exit = True
    thread.join()
    if runtime.server.shutdown_incomplete:
        raise RuntimeError("Server exited with incomplete cleanup.")
    return True


def main():
    runtime = None
    thread = None
    errors = []
    sock = None
    commands = Queue()
    pending_failure = None

    def record_failure(message):
        nonlocal pending_failure
        pending_failure = message

    try:
        sock = bind_local_socket(0)
        runtime = create_runtime(sock)

        def serve():
            try:
                runtime.run()
            except BaseException as exc:
                errors.append(exc)

        thread = Thread(target=serve, name="eload-desktop-webui-server")
        thread.start()
        deadline = monotonic() + STARTUP_TIMEOUT
        while thread.is_alive() and monotonic() < deadline:
            if runtime.ready():
                break
            sleep(0.05)
        else:
            raise RuntimeError("Owned WebUI did not become ready.")
        emit("ready", url=runtime.url)
        Thread(target=read_commands, args=(sys.stdin.fileno(), commands),
               name="eload-desktop-control", daemon=True).start()
        while thread.is_alive():
            try:
                command = commands.get(timeout=0.1)
            except Empty:
                continue
            if command == "shutdown":
                # Do not consume a previous fault in an owner retry against
                # a listener which has already begun exiting.
                if (runtime.server.should_exit or not thread.is_alive()
                        or runtime.socket.fileno() < 0):
                    raise RuntimeError("Owned WebUI exited before shutdown retry.")
                if request_shutdown(runtime, thread, record_failure=record_failure):
                    if errors:
                        raise RuntimeError("Owned WebUI failed during shutdown.") from errors[0]
                    return 0
            elif command == "eof":
                # Parent is gone: use the existing externally initiated exit
                # contract. Drain owned work; no kill, implicit OFF or VISA retry.
                runtime.server.should_exit = True
                thread.join()
                if errors:
                    raise RuntimeError("Owned WebUI failed during parent pipe EOF.") from errors[0]
                prior = {"prior_failure": pending_failure} if pending_failure is not None else {}
                if not runtime.server.finish_owned_drain(**prior):
                    print("Desktop parent lost; terminal cleanup not confirmed.", file=sys.stderr)
                    raise RuntimeError("Desktop parent lost; terminal cleanup not confirmed.")
                return 0
        raise RuntimeError("Owned WebUI exited unexpectedly.")
    except Exception as exc:
        emit("error", message=f"{type(exc).__name__}: {exc}")
        if runtime is not None:
            # The listener may have failed before reaching Uvicorn shutdown.
            # Join it before taking over its terminal drain; do not leave a
            # non-daemon Monitor or an active job behind a dead HTTP listener.
            if thread is not None and thread.is_alive():
                runtime.server.should_exit = True
                thread.join()
            cause = exc.__cause__
            if isinstance(cause, ShutdownIncomplete):
                pending_failure = str(cause)
            prior = {"prior_failure": pending_failure} if pending_failure is not None else {}
            drained = runtime.server.finish_owned_drain(**prior)
            listener = (f"Listener error: {type(errors[0]).__name__}: {errors[0]}. " if errors else "")
            if drained:
                result = "Terminal drain completed."
            else:
                detail = runtime.server.shutdown_error or "Terminal cleanup was not confirmed."
                result = f"Terminal drain failed: {detail}"
            emit("error", message=listener + result)
        if sock is not None:
            sock.close()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
