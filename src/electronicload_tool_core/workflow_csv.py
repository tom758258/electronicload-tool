"""Bounded CSV handoff for measurements that can run with physical Input ON."""

import csv
from queue import Queue
from threading import Event, Lock, Thread
from time import monotonic

from .errors import LoadError


def open_csv(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        return path.open("x", encoding="utf-8", newline="")
    except FileExistsError as exc:
        raise LoadError("workflow_csv_exists", "Workflow CSV already exists.", 3) from exc
    except (PermissionError, IsADirectoryError) as exc:
        # Windows reports exclusive-create on an existing directory as
        # PermissionError instead of FileExistsError; classify it the same
        # as POSIX so the error code does not depend on the platform.
        # A permission failure on a non-directory stays a plain failure.
        if path.is_dir():
            raise LoadError("workflow_csv_exists", "Workflow CSV already exists.", 3) from exc
        raise


def _csv_failure(**details):
    return LoadError("workflow_csv_failed", "Could not create or write Workflow CSV.", 3, **details)


class PoweredMeasurementCsv:
    # Keep pending writes bounded. Wait/stall budgets limit how long file I/O can
    # delay measurement progress; Automatic still performs its existing OFF cleanup.
    _capacity = 1024
    _wait_seconds = 2
    _stall_seconds = 2
    # A blocked filesystem call can outlive its job. Allow only one such
    # writer per process. The exclusive open also protects other processes.
    _active = Lock()

    def __init__(self, path, fields):
        self.path = path
        self.fields = fields
        self.created = Event()
        self.ready = Event()
        self.abandoned = Event()
        self.rows = Queue(maxsize=self._capacity + 1)
        self._progress_lock = Lock()
        self._pending_rows = 0
        self._progress_at = None
        self.error = None
        self.close_error = None
        self.thread = Thread(target=self._write_file, name="workflow-csv", daemon=True)

    def __enter__(self):
        try:
            self.thread.start()
            if not self.ready.wait(self._wait_seconds):
                raise _csv_failure(exception_type="TimeoutError", csv_close_error="TimeoutError")
            if self.close_error and self.error is not None:
                self.error.details["csv_close_error"] = self.close_error
            self.check()
        except BaseException:
            self.abandoned.set()
            self.rows.put_nowait(None)
            raise
        return self

    def check(self):
        if self.error is not None:
            raise self.error
        with self._progress_lock:
            progress_at = self._progress_at
            if progress_at is not None and monotonic() - progress_at >= self._stall_seconds:
                raise _csv_failure(exception_type="TimeoutError")

    def write(self, row):
        self.check()
        # Only this producer can add rows. Keep a slot free for the closing signal.
        if self.rows.qsize() >= self._capacity:
            raise _csv_failure(exception_type="Full")
        with self._progress_lock:
            if not self._pending_rows:
                self._progress_at = monotonic()
            self._pending_rows += 1
            self.rows.put_nowait(row)

    def __exit__(self, exc_type, original, traceback):
        self.rows.put_nowait(None)
        try:
            self.thread.join(self._wait_seconds)
        except KeyboardInterrupt:
            self.abandoned.set()
            if isinstance(original, LoadError):
                original.details["csv_close_error"] = "KeyboardInterrupt"
                return
            raise LoadError("interrupted", "Workflow was interrupted during CSV close.", 3,
                            csv_close_error="KeyboardInterrupt") from original
        close_error = self.close_error
        if self.thread.is_alive():
            self.abandoned.set()
            close_error = "TimeoutError"
        if original is None:
            original = self.error
            if close_error and original is None:
                raise _csv_failure(exception_type=close_error, csv_close_error=close_error)
            if original is not None:
                if close_error:
                    original.details["csv_close_error"] = close_error
                raise original
        elif isinstance(original, LoadError):
            if self.error is not None and self.error is not original:
                original.details["csv_export_error"] = self.error.details["exception_type"]
            if close_error:
                original.details["csv_close_error"] = close_error

    def _write_file(self):
        if not self._active.acquire(blocking=False):
            self.error = _csv_failure(exception_type="WriterBusy")
            self.ready.set()
            return
        try:
            if self.abandoned.is_set():
                return
            with open_csv(self.path) as file:
                self.created.set()
                try:
                    if self.abandoned.is_set():
                        return
                    writer = csv.DictWriter(file, self.fields)
                    writer.writeheader()
                    file.flush()
                    self.ready.set()
                    while not self.abandoned.is_set():
                        row = self.rows.get()
                        if row is None or self.abandoned.is_set():
                            break
                        writer.writerow(row)
                        # Count a row as pending until its write returns, even with an empty queue.
                        with self._progress_lock:
                            self._pending_rows -= 1
                            self._progress_at = monotonic() if self._pending_rows else None
                except (Exception, KeyboardInterrupt) as exc:
                    self.error = _csv_failure(exception_type=type(exc).__name__)
        except LoadError as exc:
            self.error = exc
        except (Exception, KeyboardInterrupt) as exc:
            if self.created.is_set():
                self.close_error = type(exc).__name__
            else:
                self.error = _csv_failure(exception_type=type(exc).__name__)
        finally:
            self._active.release()
            self.ready.set()
