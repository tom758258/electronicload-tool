"""Tkinter launcher owning a single local server and its shutdown."""

import argparse
import errno
from queue import Empty, Queue
from threading import Thread
from time import monotonic, sleep
import webbrowser

from . import __version__
from .server import DEFAULT_PORT, bind_local_socket, create_runtime, parse_port

JOB_SHUTDOWN_TIMEOUT = 10.0
SERVER_JOIN_TIMEOUT = 3.0
STARTUP_TIMEOUT = 15.0


def bind_port(port, *, automatic):
    candidates = range(port, min(port + 100, 65536)) if automatic else (port,)
    for candidate in candidates:
        try:
            return bind_local_socket(candidate)
        except OSError as exc:
            if not automatic or (exc.errno not in {errno.EADDRINUSE, errno.EACCES}
                                 and getattr(exc, "winerror", None) not in {10048, 10013}):
                raise
    raise OSError("No available default port in the configured range.")


class Launcher:
    def __init__(self, root, port):
        import tkinter as tk
        from tkinter import ttk

        self.root = root
        self.runtime = None
        self.thread = None
        self.closing = False
        self.messages = Queue()
        root.title("Electronic Load Tool WebUI Launcher")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        frame = ttk.Frame(root, padding=16)
        frame.grid(sticky="nsew")
        self.automatic = tk.BooleanVar(value=port == DEFAULT_PORT)
        self.port = tk.StringVar(value=str(port))
        self.url = tk.StringVar(value=f"http://127.0.0.1:{port}")
        self.status = tk.StringVar(value="Not started")
        ttk.Label(frame, text=f"Electronic Load Tool {__version__}").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        self.default_check = ttk.Checkbutton(frame, text=f"Use default port {DEFAULT_PORT}",
                                             variable=self.automatic, command=self.update_port)
        self.default_check.grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Port").grid(row=2, column=0, sticky="w", pady=5)
        self.port_entry = ttk.Entry(frame, textvariable=self.port, width=24)
        self.port_entry.grid(row=2, column=1, sticky="ew")
        self.port.trace_add("write", lambda *_: self.url.set(f"http://127.0.0.1:{self.port.get()}"))
        ttk.Label(frame, text="WebUI URL").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(frame, textvariable=self.url, state="readonly", width=32).grid(
            row=3, column=1, sticky="ew")
        ttk.Label(frame, textvariable=self.status, wraplength=350).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=10)
        self.start_button = ttk.Button(frame, text="Start", command=self.start)
        self.start_button.grid(row=5, column=0, sticky="ew", padx=(0, 4))
        self.quit_button = ttk.Button(frame, text="Quit", command=self.quit)
        self.quit_button.grid(row=5, column=1, sticky="ew")
        self.update_port()
        root.after(50, self.process_messages)

    def update_port(self):
        if self.automatic.get():
            self.port.set(str(DEFAULT_PORT))
        self.port_entry.configure(state="disabled" if self.automatic.get() else "normal")

    def lock_controls(self, locked):
        state = "disabled" if locked else "normal"
        self.start_button.configure(state=state)
        self.default_check.configure(state=state)
        self.port_entry.configure(state="disabled" if locked or self.automatic.get() else "normal")

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        sock = None
        try:
            port = parse_port(self.port.get())
            sock = bind_port(port, automatic=self.automatic.get())
            runtime = create_runtime(sock)
        except (OSError, RuntimeError, argparse.ArgumentTypeError) as exc:
            if sock is not None:
                sock.close()
            self.status.set(f"Cannot start WebUI: {exc}")
            return
        self.runtime = runtime
        self.port.set(str(runtime.port))
        self.lock_controls(True)
        self.status.set("Starting WebUI…")
        self.thread = Thread(target=self.run_server, args=(runtime,), name="eload-webui-server")
        self.thread.start()
        Thread(target=self.wait_ready, args=(runtime, self.thread), daemon=True).start()

    def run_server(self, runtime):
        try:
            runtime.run()
        except Exception:
            self.messages.put(("server_error", runtime))

    def wait_ready(self, runtime, thread):
        deadline = monotonic() + STARTUP_TIMEOUT
        while thread.is_alive() and monotonic() < deadline:
            if runtime.ready():
                self.messages.put(("ready", runtime))
                return
            sleep(0.05)
        self.messages.put(("startup_failed", runtime))

    def quit(self):
        if self.closing:
            return
        if self.runtime is None:
            self.root.destroy()
            return
        self.closing = True
        self.lock_controls(True)
        self.quit_button.configure(state="disabled")
        self.status.set("Stopping WebUI jobs…")
        Thread(target=self.stop, args=(self.runtime, self.thread), daemon=True).start()

    def stop(self, runtime, thread):
        try:
            if not runtime.manager.shutdown(JOB_SHUTDOWN_TIMEOUT):
                raise TimeoutError("Active job has not finished.")
            runtime.server.should_exit = True
            if thread is not None:
                thread.join(SERVER_JOIN_TIMEOUT)
                if thread.is_alive():
                    raise TimeoutError("Server has not stopped.")
        except Exception as exc:
            self.messages.put(("shutdown_failed", str(exc)))
            return
        self.messages.put(("stopped", runtime))

    def process_messages(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "stopped":
                    self.root.destroy()
                    return
                if kind == "shutdown_failed":
                    self.status.set(f"Shutdown incomplete: {value}")
                    self.closing = False
                    self.quit_button.configure(state="normal")
                elif value is self.runtime and not self.closing:
                    if kind == "ready":
                        self.status.set("Running")
                        try:
                            if not webbrowser.open(value.url):
                                self.status.set("Running; open the URL in your browser.")
                        except Exception:
                            self.status.set("Running; open the URL in your browser.")
                    elif kind in {"startup_failed", "server_error"}:
                        self.status.set("Startup failed. Quit to close the owned server.")
        except Empty:
            pass
        self.root.after(50, self.process_messages)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Electronic Load Tool WebUI launcher")
    parser.add_argument("--version", action="version",
                        version=f"electronicload-tool-webui-launcher {__version__}")
    parser.add_argument("--port", type=parse_port, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception as exc:
        parser.exit(1, f"Cannot open GUI launcher: {type(exc).__name__}\n")
    Launcher(root, args.port)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
