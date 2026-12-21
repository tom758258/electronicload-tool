"""Bounded monitor sharing the foreground manager's I/O ownership."""

import csv
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
import math
from threading import Thread
from time import monotonic
from uuid import uuid4

from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.visa import require_trusted_session, resource_identity

from . import commands

SAMPLE_LIMIT = 5000
INTERVAL = 1.0
METRICS = ("voltage_v", "current_a", "power_w")


class Monitor:
    """All state transitions are under the JobManager condition.

    The monitor owns I/O only during a complete measure/input-state pair.
    Foreground admission prevents a new pair and waits for the current pair.
    """

    def __init__(self, condition, simulator, foreground_active, invalidate_identity, on_sample=None):
        self.cv = condition
        self.simulator = simulator
        self.foreground_active = foreground_active
        self.invalidate_identity = invalidate_identity
        self.on_sample = on_sample
        self.mode = None
        self.thread = None
        self.reading = False
        self.failure_revision = 0
        self.csv_close_failure_revision = 0
        self.failed_generation = None
        self.failed_resource_identity = None
        self.last_trust_loss = None
        self.cancel = False
        self.data = None
        self.samples = deque(maxlen=SAMPLE_LIMIT)

    @property
    def running(self):
        return self.thread is not None

    def _change(self, **values):
        if self.data is not None and any(self.data.get(k) != v for k, v in values.items()):
            self.data.update(values)
            self.data["revision"] += 1

    def start(self, context, csv_target=None):
        self.mode = context["mode"]
        self.cancel = False
        self.samples.clear()
        self.data = {"monitor_id": uuid4().hex, "context_generation": context["context_generation"],
                     "active": True, "status": "busy" if self.foreground_active() else "running",
                     "stale": False, "error": None, "revision": 1, "last_success": None}
        if csv_target is not None:
            self.data["csv_artifact"] = {"filename": csv_target.name, "status": "pending", "rows_written": 0}
        self.thread = Thread(target=self._run, args=(context, csv_target), name="eload-webui-monitor")
        try:
            self.thread.start()
        except RuntimeError:
            self.thread = None
            self.data = None
            raise

    def stop(self):
        if self.running:
            self.cancel = True
            self._change(status="stopping")
            self.cv.notify_all()

    def invalidate(self):
        self.stop()
        self.data = None
        self.samples.clear()

    @staticmethod
    def unsafe_live_error(error):
        if not error or commands.pre_execution_csv_failure(error):
            return False
        details = error.get("details") or {}
        cleanup = details.get("cleanup") or {}
        original = details.get("original_error") or {}
        cleanup = cleanup if isinstance(cleanup, dict) else {}
        original = original if isinstance(original, dict) else {}
        return (cleanup.get("reason") == "session_untrusted"
                or original.get("code") in {"query_failed", "write_failed", "invalid_response",
                                            "invalid_range_readback", "cleanup_failed", "trace_session_untrusted"}
                or error.get("code") in {"query_failed", "write_failed", "invalid_response",
                                      "invalid_identity", "identity_mismatch", "visa_manager_failed",
                                      "visa_open_failed", "visa_configure_failed", "cleanup_failed",
                                      "execution_failed", "trace_session_untrusted"}
                or details.get("input_state") == "UNKNOWN" or bool(details.get("cleanup_errors"))
                or details.get("communication_untrusted") is True
                or details.get("feed_stop_unconfirmed") is True)

    def _unsafe_error(self, error):
        if self.mode == "live" and self.unsafe_live_error(error):
            return True
        error = error or {}
        details = error.get("details") or {}
        # A Clear that attempted OFF but still observes ON requires manual
        # action, not automatic sampling. Preserve the actual ON evidence.
        if (error.get("code") == "protection_clear_unexpected_on"
                and details.get("off_attempted") is True
                and details.get("input_state") != "OFF"
                and details.get("operator_action_required") is True):
            return True
        if self.mode == "simulate":
            try:
                require_trusted_session(self.simulator)
            except LoadError:
                return True
        if commands.pre_execution_csv_failure(error):
            return False
        return (error.get("code") in {"execution_failed", "cleanup_failed", "trace_session_untrusted",
                                      "sequence_cleanup_unconfirmed", "workflow_cleanup_unconfirmed"}
                or details.get("input_state") == "UNKNOWN"
                or details.get("feed_stop_unconfirmed") is True
                or details.get("cleanup_failed") is True
                or bool(details.get("cleanup_errors")))

    def foreground_changed(self, error=None):
        if not self.running or self.cancel or self.data is None:
            return
        if self.foreground_active():
            self._change(status="busy", stale=self.data["last_success"] is not None or self.data["stale"])
        else:
            # No auto-resume after loss of trust or an uncertain execution.
            if self._unsafe_error(error):
                self.cancel = True
                self._change(status="stopping", stale=True, error="monitor_untrusted")
            else:
                self._change(status="running")
        self.cv.notify_all()

    def snapshot(self, generation, after=0):
        # Keep the latest LIVE monitor loss for this generation even after a
        # new Start replaces the old monitor ID and sample buffer.
        loss = self.last_trust_loss if self.failed_generation == generation else None
        if self.data is None:
            return {"monitor_id": None, "context_generation": generation, "active": False,
                    "status": "idle", "stale": False, "error": None, "revision": 0,
                    "last_success": None, "last_trust_loss": loss, "samples": []}
        return {**deepcopy(self.data), "last_trust_loss": loss,
                "samples": [deepcopy(s) for s in self.samples if s["sequence"] > after]}

    def _run(self, context, csv_target=None):
        next_read = monotonic()
        sequence = 0
        file = writer = None
        rows_written = 0
        csv_failed = False

        def artifact(status):
            if self.data is not None and csv_target is not None:
                self._change(csv_artifact={"filename": csv_target.name, "status": status,
                                           "rows_written": rows_written})

        def csv_failure(code):
            nonlocal csv_failed
            csv_failed = True
            with self.cv:
                self.cancel = True
                # Do not replace a concurrent instrument trust-loss diagnostic.
                if self.data is not None and not self.data.get("error"):
                    self._change(error=code)
                artifact("incomplete" if file is not None else "not_confirmed")
                self.cv.notify_all()

        try:
            if csv_target is not None:
                with self.cv:
                    if self.cancel:
                        return
                # No file I/O while owning the manager lock or instrument slot.
                try:
                    if csv_target.resolve() != csv_target:
                        raise OSError("CSV target changed")
                    csv_target.parent.mkdir(parents=True, exist_ok=True)
                    if csv_target.resolve() != csv_target:
                        raise OSError("CSV target changed")
                    try:
                        file = csv_target.open("x", encoding="utf-8", newline="")
                    except FileExistsError:
                        csv_failure("monitor_csv_exists")
                        return
                    except (PermissionError, IsADirectoryError):
                        # Windows exclusive-create on an existing directory.
                        # Only the exclusive create is classified; a failed
                        # directory query falls back to the plain failure
                        # instead of escaping this background thread.
                        try:
                            existing_dir = csv_target.is_dir()
                        except OSError:
                            existing_dir = False
                        csv_failure("monitor_csv_exists" if existing_dir
                                    else "monitor_csv_failed")
                        return
                    writer = csv.DictWriter(file, ("sequence", "timestamp", *METRICS, "input_state"))
                    writer.writeheader()
                    file.flush()
                except (OSError, RuntimeError, csv.Error):
                    csv_failure("monitor_csv_failed")
                    return
                with self.cv:
                    artifact("recording")
                    self.cv.notify_all()
            while True:
                with self.cv:
                    while not self.cancel:
                        if self.foreground_active():
                            self._change(status="busy", stale=self.data["last_success"] is not None or self.data["stale"])
                            self.cv.wait()
                        else:
                            remaining = next_read - monotonic()
                            if remaining <= 0:
                                break
                            self.cv.wait(remaining)
                    if self.cancel:
                        return
                    self.reading = True
                    self._change(status="running")
                sample = accepted = None
                error = None
                unsafe = False
                try:
                    measurement = commands.execute("measure", context, self.simulator)
                    input_result = commands.execute("input-state", context, self.simulator)
                    values = {key: measurement.get(key) for key in METRICS}
                    if any(type(v) not in (float, int) or not math.isfinite(v)
                           for v in values.values()):
                        raise LoadError("invalid_response", "Monitor returned invalid measurements.")
                    input_state = input_result.get("input_state")
                    if input_state not in ("ON", "OFF"):
                        raise LoadError("invalid_response", "Monitor returned an unknown Input state.")
                    sequence += 1
                    sample = {**values, "input_state": input_state, "sequence": sequence,
                              "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
                except LoadError as exc:
                    error = exc.code
                    unsafe = self._unsafe_error(exc.as_dict())
                except Exception:
                    error = "execution_failed"
                    unsafe = True
                finally:
                    with self.cv:
                        # Stop/context invalidation does not publish a late reading.
                        # Stop must not hide an in-flight communication failure
                        # from a waiting LIVE job.
                        if unsafe and self.mode == "live":
                            self.failure_revision += 1
                            self.failed_generation = context["context_generation"]
                            self.failed_resource_identity = resource_identity(context["resource"])
                            self.last_trust_loss = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                            self.invalidate_identity(self.failed_generation)
                            # A concurrent explicit Stop still publishes the
                            # loss (not a late sample) for this same monitor.
                            if self.data is not None:
                                self._change(stale=True, error=error)
                                self.data["revision"] += 1
                        self.reading = False
                        next_read = monotonic() + INTERVAL
                        if not self.cancel:
                            if sample is not None:
                                if self.on_sample is not None:
                                    self.on_sample(context, sample)
                                self.samples.append(sample)
                                accepted = sample
                                self.data["revision"] += 1
                                self._change(last_success=sample["timestamp"], stale=False, error=None)
                            else:
                                self._change(stale=True, error=error)
                            if self.foreground_active():
                                self._change(status="busy", stale=self.data["last_success"] is not None
                                             or self.data["stale"])
                            if unsafe:
                                self.cancel = True
                        self.cv.notify_all()
                if accepted is not None and writer is not None:
                    # The accepted sample belongs to this monitor even if Stop
                    # arrives during the write. A foreground job can now run.
                    try:
                        writer.writerow(accepted)
                        file.flush()
                        rows_written += 1
                    except (OSError, csv.Error):
                        csv_failure("monitor_csv_failed")
                        return
                    with self.cv:
                        artifact("recording")
                        self.cv.notify_all()
        finally:
            if file is not None:
                try:
                    file.close()
                except OSError:
                    with self.cv:
                        self.csv_close_failure_revision += 1
                    csv_failure("monitor_csv_failed")
            with self.cv:
                if csv_target is not None:
                    if csv_failed or (self.data is not None and self.data.get("error")):
                        artifact("incomplete" if file is not None else "not_confirmed")
                    else:
                        artifact("complete" if file is not None else "not_confirmed")
                self.reading = False
                self.thread = None
                self._change(active=False, status="stopped")
                self.cv.notify_all()
