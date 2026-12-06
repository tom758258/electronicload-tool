"""Tkinter launcher owning a single local server and its shutdown."""

import argparse
import errno
from pathlib import Path
import sys
from queue import Empty, Queue
from threading import Thread
from time import monotonic, sleep
import webbrowser

from . import __version__
from .server import DEFAULT_PORT, HOST, bind_local_socket, create_runtime, parse_port

JOB_SHUTDOWN_TIMEOUT = 10.0
STARTUP_TIMEOUT = 15.0


class NoAvailablePort(OSError):
    """All candidates in the automatic port range failed to bind."""


def port_conflict(exc):
    if getattr(exc, "winerror", None) == 10013 or exc.errno == errno.EACCES:
        return "access denied"
    if getattr(exc, "winerror", None) == 10048 or exc.errno == errno.EADDRINUSE:
        return "in use"
    return None


def bind_port(port, *, automatic):
    candidates = range(port, min(port + 100, 65536)) if automatic else (port,)
    for candidate in candidates:
        try:
            return bind_local_socket(candidate)
        except OSError as exc:
            if not automatic or port_conflict(exc) is None:
                raise
    raise NoAvailablePort(
        f"No available port was found in {candidates[0]}..{candidates[-1]}. "
        "Enter another port and select Start."
    )


def _apply_window_icon(root):
    if sys.platform != "win32":
        return
    import tkinter as tk

    try:
        icon = Path(__file__).with_name("assets") / "electronicload-icon.ico"
        if not icon.is_file():
            icon = Path(__file__).resolve().parents[2] / "desktop/assets/electronicload-icon.ico"
        if icon.is_file():
            root.iconbitmap(default=str(icon))
    except (OSError, tk.TclError):
        pass  # Icon availability must not prevent launcher operation.


class Launcher:
    def __init__(self, root, port, *, automatic):
        import tkinter as tk
        self.root = root
        self.runtime = None
        self.thread = None
        self.server_error = None
        self.pending_shutdown_failure = None
        self.closing = False
        self.shutdown_incomplete = False
        self.starting = False
        self.retry_after_stop = False
        self.startup_error = ""
        self.messages = Queue()
        root.title("Electronic Load Tool WebUI Launcher")
        _apply_window_icon(root)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        frame = tk.Frame(root, padx=16, pady=14)
        frame.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)
        self.automatic = tk.BooleanVar(value=automatic)
        self.port = tk.StringVar(value=str(port))
        self.url = tk.StringVar(value=f"http://{HOST}:{port}")
        self.status = tk.StringVar(value="Ready")
        self.config_frame = tk.Frame(frame)
        self.config_frame.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.config_frame.columnconfigure(1, weight=1)
        self.default_check = tk.Checkbutton(
            self.config_frame, text=f"Use default port {DEFAULT_PORT}",
            variable=self.automatic, command=self.update_port)
        self.default_check.grid(row=0, column=0, columnspan=2, sticky="w")
        tk.Label(self.config_frame, text="Port").grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.port_entry = tk.Entry(self.config_frame, textvariable=self.port, width=10)
        self.port_entry.grid(row=1, column=1, sticky="w", pady=(10, 0))
        self.port.trace_add("write", lambda *_: self.update_url())
        tk.Label(frame, text="URL").grid(row=1, column=0, sticky="w", pady=(10, 0))
        tk.Label(frame, textvariable=self.url, anchor="w").grid(
            row=1, column=1, sticky="ew", pady=(10, 0))
        self.status_label = tk.Label(frame, textvariable=self.status, anchor="w", justify="left")
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self.status.trace_add("write", lambda *_: self.update_status_wrap())
        button_row = tk.Frame(frame)
        button_row.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        self.start_button = tk.Button(button_row, text="Start", width=10, command=self.start)
        self.start_button.grid(row=0, column=0, padx=(0, 8))
        self.quit_button = tk.Button(button_row, text="Quit", width=10, command=self.quit)
        self.quit_button.grid(row=0, column=1)
        self.update_port()
        root.after(50, self.process_messages)

    def update_port(self):
        if self.automatic.get():
            self.port.set(str(DEFAULT_PORT))
        self.port_entry.configure(state="disabled" if self.automatic.get() else "normal")
        self.update_url()

    def update_url(self):
        try:
            port = parse_port(self.port.get())
        except argparse.ArgumentTypeError:
            self.url.set(f"http://{HOST}:")
        else:
            self.url.set(f"http://{HOST}:{port}")

    def update_status_wrap(self):
        # Long recovery evidence must remain readable; ordinary launcher text
        # uses the same natural size as the companion tools.
        recovery = self.status.get().startswith(
            ("Shutdown incomplete:", "WebUI exited:", "Initial shutdown issue:")
        )
        self.status_label.configure(wraplength=350 if recovery else 0)

    def lock_controls(self, locked):
        state = "disabled" if locked else "normal"
        self.start_button.configure(state=state)
        self.default_check.configure(state=state)
        self.port_entry.configure(state="disabled" if locked or self.automatic.get() else "normal")

    def show_fallback(self, message, *, title="Start failed"):
        from tkinter import messagebox

        self.automatic.set(False)
        for widget in (self.config_frame, self.start_button):
            widget.grid()
        self.lock_controls(False)
        self.quit_button.configure(state="normal")
        self.status.set(message)
        if title == "Start failed":
            # Exception details may be long enough to push Start/Quit off screen.
            self.status_label.configure(wraplength=350)
        self.root.update_idletasks()
        self.root.deiconify()
        self.root.lift()
        messagebox.showerror(title, message, parent=self.root)

    def show_running(self):
        for widget in (self.config_frame, self.start_button):
            widget.grid_remove()
        self.status.set(f"Running at {self.url.get()}")
        self.root.update_idletasks()
        self.root.deiconify()

    def start(self, *, automatic=False):
        if self.closing or self.runtime is not None:
            return
        try:
            port = parse_port(self.port.get())
        except argparse.ArgumentTypeError as exc:
            self.show_fallback(str(exc), title="Invalid port")
            return
        try:
            sock = bind_port(port, automatic=automatic)
        except NoAvailablePort as exc:
            self.show_fallback(str(exc), title="No available port")
            return
        except (OSError, RuntimeError) as exc:
            conflict = port_conflict(exc) if isinstance(exc, OSError) else None
            if not automatic and conflict is not None:
                reason = (f"Port {port} is already in use." if conflict == "in use"
                          else f"Access to bind port {port} was denied.")
                self.show_fallback(
                    f"{reason} Enter another port and select Start.", title="Port unavailable"
                )
            else:
                self.show_fallback(f"Cannot start WebUI: {exc}. Enter a port and select Start.")
            return
        try:
            runtime = create_runtime(sock)
        except (OSError, RuntimeError, argparse.ArgumentTypeError) as exc:
            sock.close()
            self.show_fallback(f"Cannot start WebUI: {exc}. Enter a port and select Start.")
            return
        self.runtime = runtime
        self.server_error = None
        self.pending_shutdown_failure = None
        self.starting = True
        if runtime.port != DEFAULT_PORT:
            self.automatic.set(False)
        self.port.set(str(runtime.port))
        self.lock_controls(True)
        self.status.set("Starting WebUI…")
        self.thread = Thread(target=self.run_server, args=(runtime,), name="eload-webui-server")
        try:
            self.thread.start()
        except RuntimeError as exc:
            runtime.socket.close()
            self.thread = None
            self.begin_stop(retry=True, message=f"Cannot start WebUI: {exc}")
            return
        try:
            Thread(target=self.wait_ready, args=(runtime, self.thread), daemon=True).start()
        except RuntimeError as exc:
            self.begin_stop(retry=True, message=f"Cannot check WebUI readiness: {exc}")

    def run_server(self, runtime):
        try:
            runtime.run()
        except BaseException as exc:
            # Join must distinguish a terminal exception from a clean exit.
            self.server_error = exc
        finally:
            self.messages.put(("server_exited", runtime))

    def wait_ready(self, runtime, thread):
        deadline = monotonic() + STARTUP_TIMEOUT
        try:
            while thread.is_alive() and monotonic() < deadline:
                if runtime.ready():
                    self.messages.put(("ready", runtime))
                    return
                sleep(0.05)
        except Exception:
            pass
        self.messages.put(("startup_failed", runtime))

    def quit(self):
        if self.closing:
            return
        if self.runtime is None:
            self.root.destroy()
            return
        self.begin_stop()

    def begin_stop(self, *, retry=False, message=""):
        self.closing = True
        self.shutdown_incomplete = False
        self.starting = False
        self.retry_after_stop = retry
        self.startup_error = message
        self.lock_controls(True)
        self.quit_button.configure(state="disabled")
        self.status.set("Stopping WebUI jobs…")
        if retry:
            # Startup is initially hidden; show progress before an owned drain.
            self.root.deiconify()
        try:
            Thread(target=self.stop, args=(self.runtime, self.thread), daemon=True).start()
        except RuntimeError as exc:
            self.messages.put(("shutdown_failed", (self.runtime, str(exc))))

    def stop(self, runtime, thread):
        from .jobs import ShutdownIncomplete

        def listener_exiting():
            return thread is not None and (
                runtime.server.should_exit or self.server_error is not None or not thread.is_alive())

        try:
            # A dead/closing listener cannot offer recovery. Do not consume a
            # cleanup fault via keep_open=True before the terminal drain.
            if listener_exiting():
                thread.join()
                raise RuntimeError("WebUI listener has exited.")
            if not runtime.manager.shutdown(JOB_SHUTDOWN_TIMEOUT):
                raise TimeoutError("Active job has not finished.")
            # An explicit Retry that successfully drained owned work has
            # acknowledged the previous fault. Do not mark a later, unrelated
            # listener failure as a failure of this completed drain.
            self.pending_shutdown_failure = None
            runtime.server.should_exit = True
            if thread is not None:
                # After server exit starts, outstanding HTTP/native dialogs
                # must finish; a stopped listener cannot offer Recovery.
                thread.join()
                if runtime.server.shutdown_incomplete:
                    raise RuntimeError("Server exited with incomplete cleanup.")
                if self.server_error is not None:
                    raise RuntimeError("WebUI server failed.") from self.server_error
        except Exception as exc:
            message = str(exc)
            # A recoverable drain may consume a CSV/VISA fault before the
            # listener exits, even before Tk processes the queued warning.
            # Keep it until this owner finishes or starts a new runtime.
            if isinstance(exc, ShutdownIncomplete):
                self.pending_shutdown_failure = message
            if listener_exiting():
                thread.join()
                # No listener remains for Recovery. Report the original issue
                # as history and the terminal result as the current state.
                message = f"Initial shutdown issue: {message}"
                if self.server_error is not None:
                    message += f" Listener error: {type(self.server_error).__name__}: {self.server_error}."
                # If the listener exited during the first drain, that attempt
                # may already have consumed a terminal CSV/VISA fault.
                prior = ({"prior_failure": self.pending_shutdown_failure}
                         if self.pending_shutdown_failure is not None else {})
                if runtime.server.finish_owned_drain(**prior):
                    message += " Terminal drain completed."
                else:
                    detail = runtime.server.shutdown_error or "Terminal cleanup was not confirmed."
                    message += f" Terminal drain failed: {detail}"
                runtime.server.should_exit = True
                message += (" WebUI listener has exited; recovery through it is unavailable. "
                            "Instrument Input OFF is not confirmed; independently make the DUT safe if needed.")
                self.messages.put(("shutdown_terminal", (runtime, message)))
            else:
                self.messages.put(("shutdown_failed", (runtime, message)))
            return
        self.messages.put(("stopped", runtime))

    def process_messages(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "stopped" and value is self.runtime:
                    self.runtime = self.thread = None
                    self.closing = False
                    self.shutdown_incomplete = False
                    if self.retry_after_stop:
                        self.show_fallback(f"{self.startup_error}. Enter a port and select Start.")
                    else:
                        self.root.destroy()
                        return
                elif kind in {"shutdown_failed", "shutdown_terminal"}:
                    runtime, message = value
                    if runtime is self.runtime:
                        terminal = kind == "shutdown_terminal"
                        prefix = "WebUI exited" if terminal else "Shutdown incomplete"
                        self.status.set(f"{prefix}: {message}")
                        self.closing = False
                        self.shutdown_incomplete = not terminal
                        if terminal:
                            # The owner already joined/drained the dead listener.
                            # Dismiss the warning without retrying I/O.
                            self.runtime = self.thread = None
                            if (self.retry_after_stop and not runtime.server.started
                                    and not runtime.server.shutdown_incomplete and self.server_error is not None):
                                # A startup failure can offer an explicit port retry.
                                # Never report a failed terminal run as stopped.
                                self.show_fallback(f"{message} Enter a port and select Start.")
                                continue
                        self.quit_button.configure(state="normal")
                        # Initial startup is hidden; never hide a cleanup warning.
                        self.root.deiconify()
                elif value is self.runtime and not self.closing and not self.shutdown_incomplete:
                    if kind == "ready" and self.starting and self.thread.is_alive():
                        self.starting = False
                        self.show_running()
                        try:
                            if not webbrowser.open(value.url):
                                self.status.set("Running; open the URL in your browser.")
                        except Exception:
                            self.status.set("Running; open the URL in your browser.")
                    elif kind == "server_exited" or (kind == "startup_failed" and self.starting):
                        self.begin_stop(retry=True, message="WebUI server did not remain ready")
        except Empty:
            pass
        # A server_exited notification is queued before its sender returns.
        # Recheck ownership on every poll after an incomplete Quit, including
        # when the only notification was consumed while the thread was alive.
        if (self.runtime is not None and not self.closing and self.shutdown_incomplete
                and self.thread is not None and not self.thread.is_alive()):
            self.begin_stop()
        self.root.after(50, self.process_messages)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Electronic Load Tool WebUI launcher")
    parser.add_argument("--version", action="version",
                        version=f"electronicload-tool-webui-launcher {__version__}")
    parser.add_argument("--port", type=parse_port, help=f"Port (default: {DEFAULT_PORT}, automatic fallback)")
    args = parser.parse_args(argv)
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception as exc:
        parser.exit(1, f"Cannot open GUI launcher: {type(exc).__name__}\n")
    root.withdraw()
    launcher = Launcher(root, args.port if args.port is not None else DEFAULT_PORT,
                        automatic=args.port is None)
    root.after(0, lambda: launcher.start(automatic=args.port is None))
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
