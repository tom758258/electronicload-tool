"""Single foreground job, immutable admission snapshot and bounded results."""

from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import DecimalException
import json
from itertools import islice
import logging
from pathlib import Path
from threading import Condition, Event
from time import monotonic
from uuid import uuid4

from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID
from electronicload_tool_core.simulator import ControlSimulator, Simulator
from electronicload_tool_core.control import list_repeat_is_infinite
from electronicload_tool_core.visa import resource_identity
from electronicload_tool_core.workflows import (MAX_RETAINED_MEASUREMENT_SAMPLES, MAX_SAMPLES,
                                                MEASUREMENT_COMMANDS, requires_input_on)

from . import commands
from .monitor import Monitor
from .desktop import csv_path

HISTORY_LIMIT = 100


class RequestError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


class ShutdownIncomplete(RuntimeError):
    """Owned work drained, but its cleanup is not confirmed."""


def invalid(message):
    return RequestError(400, "invalid_request", message)


def exact_fields(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= set(value):
        raise invalid("Missing required object fields.")
    if set(value) - set(required) - set(optional):
        raise invalid("Unknown or inapplicable object fields.")


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class JobManager:
    def __init__(self):
        self._cv = Condition()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="eload-webui")
        self._simulator = ControlSimulator()
        self._system_query_simulator = Simulator()
        self._jobs = OrderedDict()
        self._active = None
        self._cancel_event = None
        self._trace_safety = {}
        self._trace_revision = 0
        # Only unresolved warnings, independent of bounded/clearable job history.
        self._protection_warnings = set()
        self._protection_revision = 0
        self._load_warnings = {}
        self._load_revision = 0
        self._closing = False
        self._shutdown_timed_out = False
        self._shutdown_capture = None
        self._shutdown_faults = set()
        self._shutdown_monitor_close_revision = None
        self._monitor_start_revision = 0
        self._monitor = Monitor(self._cv, self._simulator, lambda: self._active is not None,
                                self._invalidate_identity, self._record_monitor_input)
        self._context = {
            "mode": "live", "resource": None, "backend": "system",
            "expected_model_id": MODEL_ID, "detected_model_id": None,
            "planning_model_id": MODEL_ID, "context_generation": 0,
            "hardware_writes": "locked",
        }

    def _invalidate_identity(self, generation):
        if self._context["context_generation"] == generation:
            self._context.update(detected_model_id=None)

    def _context_snapshot(self):
        context = deepcopy(self._context)
        safety = self._trace_safety.get(context["mode"])
        if safety:
            context["trace_safety"] = deepcopy(safety)
        context["protection_safety"] = self._protection_snapshot(context)
        context["load_safety"] = self._load_snapshot(context)
        context.update(self._context_availability(context))
        return context

    @staticmethod
    def _protection_key(context):
        return context["mode"], resource_identity(context["resource"])

    def _protection_snapshot(self, context):
        return {"required": self._protection_key(context) in self._protection_warnings,
                "revision": self._protection_revision}

    def _set_protection_warning(self, context, required):
        # Called under the condition, in serialized I/O completion order.
        if context["mode"] == "dry-run":
            return
        key = self._protection_key(context)
        if required != (key in self._protection_warnings):
            if required:
                self._protection_warnings.add(key)
            else:
                self._protection_warnings.discard(key)
            self._protection_revision += 1

    def _record_monitor_input(self, context, sample):
        if sample["input_state"] == "OFF":
            self._set_protection_warning(context, False)

    def _record_protection_safety(self, job, status, result, error):
        context = job["context"]
        details = (error or {}).get("details") or {}
        if (job["command"] == "protection-clear" and status == "failed"
                and details.get("clear_attempted") and details.get("operator_action_required")
                and details.get("input_state") != "OFF"):
            self._set_protection_warning(context, True)
        elif status == "completed" and isinstance(result, dict) and result.get("input_state") == "OFF":
            self._set_protection_warning(context, False)
        elif (status == "failed" and not self._monitor.unsafe_live_error(error)
              and not details.get("cleanup_failed") and details.get("input_state") != "ON"):
            # A trusted partial/Protection error may confirm OFF. An uncertain
            # reply or cleanup failure cannot resolve an independent warning.
            partial = details.get("partial")
            if ((isinstance(partial, dict) and partial.get("input_state") == "OFF") or
                    job["command"].startswith("protection-") and details.get("input_state") == "OFF"):
                self._set_protection_warning(context, False)
        job["protection_safety"] = self._protection_snapshot(context)

    def _load_snapshot(self, context):
        return {"state": self._load_warnings.get(self._protection_key(context)),
                "revision": self._load_revision}

    def _record_load_safety(self, job, status, result, error):
        context = job["context"]
        if context["mode"] == "dry-run":
            return
        key = self._protection_key(context)
        prior = self._load_warnings.get(key)
        code = (error or {}).get("code")
        details = (error or {}).get("details") or {}
        cleanup = details.get("cleanup") or {}
        if job["command"] in commands.LONG_COMMANDS and (
                code in {"sequence_cleanup_unconfirmed", "workflow_cleanup_unconfirmed"}
                or job.get("load_mutation_possible") and code == "execution_failed"
                and details.get("input_state") not in {"ON", "OFF"}):
            self._load_warnings[key] = (
                "session_untrusted" if cleanup.get("reason") == "session_untrusted"
                or code == "execution_failed"
                or bool(details.get("cleanup_errors"))
                or (details.get("original_error") or {}).get("code") in {
                    "query_failed", "write_failed", "invalid_response", "invalid_range_readback",
                    "invalid_identity", "identity_mismatch", "trace_session_untrusted"}
                or details.get("communication_untrusted") is True
                or (cleanup.get("error") or {}).get("code") in {
                    "query_failed", "write_failed", "invalid_response", "cleanup_failed",
                    "trace_session_untrusted", "invalid_identity", "identity_mismatch"}
                else "off_unconfirmed")
        elif prior == "off_unconfirmed" and job["command"] in {"input-state", "input-off"}:
            if status == "completed" and result.get("input_state") == "OFF":
                self._load_warnings.pop(key, None)
            elif self._monitor.unsafe_live_error(error):
                self._load_warnings[key] = "session_untrusted"
        if self._load_warnings.get(key) != prior:
            self._load_revision += 1
        job["load_safety"] = self._load_snapshot(context)

    def _load_recovery(self, context):
        state = self._load_warnings.get(self._protection_key(context))
        if state == "session_untrusted":
            return set()
        if state == "off_unconfirmed":
            return {"input-state", "input-off"}
        return None

    def _check_load_recovery(self, command, context):
        allowed = self._load_recovery(context)
        if allowed is not None and command not in allowed:
            raise RequestError(409, "load_recovery_required",
                               "Load cleanup is unconfirmed; follow the safety warning.")

    def context(self):
        with self._cv:
            return self._context_snapshot()

    def _recovery_commands(self, context):
        safety = self._trace_safety.get(context["mode"])
        if not safety:
            return None
        if (safety["state"] == "session_untrusted"
                or resource_identity(safety["resource"]) != resource_identity(context["resource"])):
            return set()
        allowed = {"input-state", "input-off"}
        if safety["input_state"] == "OFF":
            allowed.add("trace-configure")
        return allowed

    def _monitor_context_allowed(self, context):
        return context["mode"] == "simulate" or (context["mode"] == "live" and bool(context["resource"]))

    def _context_availability(self, context):
        allowed = commands.context_commands(context)
        recovery = self._recovery_commands(context)
        load_recovery = self._load_recovery(context)
        if recovery is not None:
            allowed = allowed & recovery
        if load_recovery is not None:
            allowed = allowed & load_recovery
        return {"allowed_commands": sorted(allowed),
                "monitor_allowed": self._monitor_context_allowed(context)
                and recovery is None and load_recovery is None,
                "trace_safety_revision": self._trace_revision}

    def _check_trace_recovery(self, command, context):
        allowed = self._recovery_commands(context)
        if allowed is None or command in allowed:
            return
        if self._trace_safety[context["mode"]]["state"] == "session_untrusted":
            raise RequestError(409, "trace_session_untrusted",
                               "TRACE communication is untrusted; manual safety action is required.")
        raise RequestError(409, "trace_recovery_required",
                           "TRACE recovery requires the original resource, confirmed Input OFF "
                           "and successful TRACE configuration.")

    def _record_trace_safety(self, job, status, result, error):
        context = job["context"]
        mode, command = context["mode"], job["command"]
        if mode == "dry-run":
            return
        prior = self._trace_safety.get(mode)
        previous = deepcopy(prior)
        details = (error or {}).get("details") or {}
        code = (error or {}).get("code")
        trace_mutation = command in {"trace-start", "trace-configure"}
        uncertain = (code == "trace_session_untrusted"
                     or bool(details.get("cleanup_errors"))
                     or details.get("communication_untrusted") is True
                     or details.get("input_state") == "UNKNOWN"
                     or code in {"cleanup_failed", "execution_failed"})
        if (trace_mutation or prior) and uncertain:
            self._trace_safety[mode] = {"state": "session_untrusted", "code": code,
                                        "resource": context["resource"], "feed": "UNKNOWN",
                                        "input_state": "UNKNOWN"}
        elif trace_mutation and details.get("feed_stop_unconfirmed"):
            self._trace_safety[mode] = {"state": "restricted_recovery", "code": code,
                                        "resource": context["resource"], "feed": details.get("feed", "UNKNOWN"),
                                        "input_state": "UNKNOWN"}
        elif prior:
            if command in {"input-state", "input-off"}:
                if status == "completed" and result.get("input_state") in {"ON", "OFF"}:
                    prior["input_state"] = result["input_state"]
                elif code in {"query_failed", "write_failed", "invalid_response", "invalid_identity",
                              "identity_mismatch", "visa_open_failed", "visa_manager_failed",
                              "visa_configure_failed"}:
                    prior.update(state="session_untrusted", code=code, feed="UNKNOWN", input_state="UNKNOWN")
                else:
                    prior["input_state"] = "UNKNOWN"
            elif command == "trace-configure":
                if status == "completed":
                    del self._trace_safety[mode]
                elif code == "input_not_off":
                    prior["input_state"] = "ON"
        safety = self._trace_safety.get(mode)
        if safety != previous:
            self._trace_revision += 1
        if safety and self._context["mode"] == mode:
            if mode == "live":
                self._invalidate_identity(self._context["context_generation"])
            self._monitor.foreground_changed({"code": safety["code"],
                                               "details": {"feed_stop_unconfirmed": True}})

    def update_context(self, payload):
        exact_fields(payload, ("context_generation", "mode"), ("resource", "planning_model_id",
                                                                "expected_model_id"))
        mode = payload["mode"]
        if not isinstance(mode, str) or mode not in commands.MODES:
            raise invalid("Invalid execution mode.")
        resource = payload.get("resource")
        if resource is not None and (mode != "live" or not isinstance(resource, str)
                                     or not resource.strip() or len(resource) > 512):
            raise invalid("Resource is allowed only in Live mode.")
        if resource is not None:
            try:
                resource.encode("utf-8")
                commands.validate_resource(resource.strip())
            except (UnicodeEncodeError, ValueError, LoadError) as exc:
                raise invalid(str(exc)) from exc
        for field in ("planning_model_id", "expected_model_id"):
            if field in payload and payload[field] != MODEL_ID:
                raise invalid("Model is not registered.")
        if (mode == "live" and "planning_model_id" in payload
                or mode != "live" and "expected_model_id" in payload):
            raise invalid("Model field is not applicable to this mode.")
        with self._cv:
            self._check_generation(payload["context_generation"])
            if self._admission_closed():
                raise RequestError(503, "shutting_down", "Server is stopping.")
            normalized_resource = resource.strip() if resource is not None else None
            if mode != self._context["mode"] or normalized_resource != self._context["resource"]:
                self._monitor.invalidate()
                self._context.update(mode=mode, resource=normalized_resource,
                                     detected_model_id=None, hardware_writes=("core_checked" if normalized_resource else "locked"),
                                     context_generation=self._context["context_generation"] + 1)
            return self._context_snapshot()

    def _check_generation(self, generation):
        if type(generation) is not int:
            raise invalid("Context generation must be an integer.")
        if generation != self._context["context_generation"]:
            raise RequestError(409, "stale_context", "Device context changed; refresh first.")

    def validate_settings(self, payload):
        exact_fields(payload, ("command", "parameters", "context_generation"))
        command = payload["command"]
        if not isinstance(command, str) or command not in commands.DYNAMIC_SETUP_COMMANDS | {"trace-configure", "sequence"}:
            raise invalid("Only implemented settings may be validated.")
        with self._cv:
            self._check_generation(payload["context_generation"])
            if self._admission_closed():
                raise RequestError(503, "shutting_down", "Server is stopping.")
            model_id = (self._context["expected_model_id"] if self._context["mode"] == "live"
                        else self._context["planning_model_id"])
        preview = None
        try:
            if command == "trace-configure":
                preview = commands.trace_configuration_preview(payload["parameters"])
            elif command == "sequence":
                preview = commands.sequence_preview(payload["parameters"], model_id)
            else:
                commands.validate_parameters(command, payload["parameters"], model_id)
                if command == "set-list-cc":
                    infinite = list_repeat_is_infinite(payload["parameters"]["repeat_count"])
                    preview = {"infinite": infinite, "live_eligible": not infinite}
        except LoadError as exc:
            if command == "sequence" and exc.code == "sequence_precheck_failed":
                raise invalid(f"Step {exc.details.get('step_index')} ({exc.details.get('action')}): {exc}") from exc
            raise invalid(str(exc)) from exc
        except (ValueError, DecimalException, OverflowError, TypeError) as exc:
            raise invalid(str(exc)) from exc
        with self._cv:
            self._check_generation(payload["context_generation"])
            if self._admission_closed():
                raise RequestError(503, "shutting_down", "Server is stopping.")
        return {"ok": True, "context_generation": payload["context_generation"],
                **({"preview": preview} if preview is not None else {})}

    def submit(self, payload):
        exact_fields(payload, ("command", "runtime", "parameters"))
        command, runtime, parameters = (payload[k] for k in ("command", "runtime", "parameters"))
        if not isinstance(command, str) or command not in commands.COMMANDS:
            raise invalid("Command is not implemented in this WebUI.")
        exact_fields(runtime, ("mode", "backend", "context_generation"),
                     ("resource", "expected_model_id", "planning_model_id"))
        mode = runtime["mode"]
        if not isinstance(mode, str) or mode not in commands.MODES or runtime["backend"] != "system":
            raise invalid("Invalid execution mode or backend.")
        if mode == "live":
            if command not in commands.LIVE_COMMANDS:
                raise RequestError(403, "live_not_authorized", "Command is not authorized for WebUI LIVE.")
            if ("planning_model_id" in runtime or runtime.get("expected_model_id") != MODEL_ID
                    or "resource" not in runtime):
                raise invalid("LIVE requires the expected model and explicit resource context.")
            if command != "list-resources":
                try:
                    commands.validate_resource(runtime["resource"])
                except (LoadError, ValueError) as exc:
                    raise invalid("A valid explicit USB or ASRL INSTR resource is required.") from exc
        elif (command == "list-resources" or "resource" in runtime or "expected_model_id" in runtime
                or runtime.get("planning_model_id") != MODEL_ID):
            raise invalid("Offline requests require the registered planning model only.")
        with self._cv:
            self._check_generation(runtime["context_generation"])
            if mode != self._context["mode"] or (mode == "live" and
                    runtime["resource"] != self._context["resource"]):
                raise RequestError(409, "stale_context", "Device context changed; refresh first.")
            # Core identifies the actual instrument in every LIVE command.
            # A prior Identify job is useful UI information, not a second
            # feature authorization or physical-validation requirement.
            if self._admission_closed():
                raise RequestError(503, "shutting_down", "Server is stopping.")
            if self._active is not None:
                raise RequestError(409, "busy", "A foreground job is already active.")
            self._check_trace_recovery(command, self._context)
            self._check_load_recovery(command, self._context)
            try:
                prepared = commands.validate_parameters(command, parameters, MODEL_ID, mode=mode)
            except LoadError as exc:
                if command in commands.LONG_COMMANDS and exc.code == "unsupported_live_scope":
                    raise RequestError(403, exc.code, str(exc)) from exc
                if command in commands.LONG_COMMANDS and exc.code == "confirmation_required":
                    raise RequestError(409, exc.code, str(exc)) from exc
                if command == "sequence" and exc.code == "sequence_precheck_failed":
                    raise invalid(f"Step {exc.details.get('step_index')} ({exc.details.get('action')}): {exc}") from exc
                raise invalid(str(exc)) from exc
            except (ValueError, DecimalException, OverflowError, TypeError) as exc:
                raise invalid(str(exc)) from exc
            job_id = uuid4().hex
            job_context = self._context_snapshot()
            job = {"job_id": job_id, "command": command, "context": job_context,
                   "status": "queued", "created_at": timestamp(), "started_at": None,
                   "finished_at": None, "result": None, "error": None}
            trace_args = prepared if command in commands.CANCELLABLE_COMMANDS else None
            if command == "protection-status" and parameters.get("events") is True:
                job["events_requested"] = True
            if command in commands.CANCELLABLE_COMMANDS:
                self._cancel_event = Event() if mode != "dry-run" or command == "trace-start" else None
                if self._cancel_event is not None:
                    job["cancel_requested"] = False
                path = trace_args.get("arguments", {}).get("csv")
                if path and mode != "dry-run":
                    job["csv_artifact"] = {"filename": Path(path).name, "status": "pending"}
            if parameters.get("input_control") == "automatic" and command in commands.LONG_COMMANDS:
                job["load_mutation_possible"] = mode != "dry-run"
            self._jobs[job_id] = job
            self._active = job_id
            try:
                self._executor.submit(self._run, job_id, deepcopy(parameters),
                                      self._monitor.failure_revision, trace_args)
            except RuntimeError as exc:
                self._jobs.pop(job_id)
                self._active = None
                self._cancel_event = None
                raise RequestError(503, "unavailable", "Executor is unavailable.") from exc
            self._monitor.foreground_changed()
            self._cv.notify_all()
            return {"ok": True, "job_id": job_id, "status": job["status"],
                    "status_url": f"/api/jobs/{job_id}", "events_url": f"/api/jobs/{job_id}/events"}

    def _run(self, job_id, parameters, monitor_revision, trace_args):
        with self._cv:
            self._cv.wait_for(lambda: not self._monitor.reading)
            job = self._jobs[job_id]
            cancel = self._cancel_event
            job.update(status="running", started_at=timestamp())
            # View generations do not isolate an in-flight communication
            # failure on an equivalent explicit VISA address.
            monitor_failed = (
                job["context"]["mode"] == "live"
                and self._monitor.failure_revision != monitor_revision
                and self._monitor.failed_resource_identity == resource_identity(job["context"]["resource"])
            )
        result = error = None
        limit = MAX_RETAINED_MEASUREMENT_SAMPLES if job["command"] in MEASUREMENT_COMMANDS else MAX_SAMPLES
        progress_rows = deque(maxlen=limit)

        def record_progress(row, condition):
            with self._cv:
                progress_rows.append(row)
                if condition is not None:
                    job["progress_condition"] = condition

        if job["command"] in commands.WORKFLOW_CSV_COMMANDS:
            with self._cv:
                job["progress_samples"] = progress_rows
        status = "failed"
        dispatched = False
        execution_evidence = {}
        try:
            if monitor_failed:
                raise LoadError("monitor_untrusted",
                                "LIVE monitor lost communication before execution. "
                                "Check the instrument and explicitly submit again.", 3)
            args = (job["command"], job["context"], self._simulator)
            if cancel is not None and cancel.is_set():
                if job["command"] == "trace-start":
                    raise LoadError("trace_cancelled", "TRACE capture cancelled.", 3)
                raise LoadError("stopping", "Job stopped before dispatch.", 3)
            if job["command"] == "trace-start":
                result = commands.execute(*args, parameters, trace_args=trace_args, cancel=cancel)
            elif job["command"] in commands.LONG_COMMANDS:
                dispatched = True
                result = commands.execute(*args, parameters, long_args=trace_args, cancel=cancel,
                                          execution_evidence=execution_evidence,
                                          **({"on_progress": record_progress}
                                             if job["command"] in commands.WORKFLOW_CSV_COMMANDS else {}))
            elif job["command"] in commands.SYSTEM_QUERY_JOBS:
                result = commands.execute(*args, parameters,
                                          system_query_simulator=self._system_query_simulator)
            else:
                result = commands.execute(*args, parameters) if parameters else commands.execute(*args)
            json.dumps(result, allow_nan=False)
            status = "completed"
        except LoadError as exc:
            if (exc.code == "trace_cancelled" and not exc.details.get("cleanup_errors")
                    and not exc.details.get("csv_close_error")
                    and not exc.details.get("feed_stop_unconfirmed")
                    and not exc.details.get("communication_untrusted")
                    and exc.details.get("input_state") != "UNKNOWN"):
                status = "cancelled"
            if (job["command"] in commands.LONG_COMMANDS and exc.code == "stopping"
                    and cancel is not None and cancel.is_set()
                    and not exc.details.get("csv_close_error") and not exc.details.get("csv_export_error")
                    and not exc.details.get("cleanup_errors") and not exc.details.get("communication_untrusted")
                    and not (exc.details.get("cleanup") or {}).get("reason")
                    and not (exc.details.get("cleanup") or {}).get("error")
                    and (not (exc.details.get("cleanup") or {}).get("required")
                         or (exc.details.get("cleanup") or {}).get("off_confirmed"))):
                status = "cancelled"
            error = exc.as_dict()
            try:
                json.dumps(error, allow_nan=False)
            except (ValueError, TypeError):
                error = {"code": exc.code, "message": "Core error details cannot be serialized."}
            result = None
        except Exception:
            result = None
            error = {"code": "execution_failed", "message": "Command execution failed."}
        finally:
            with self._cv:
                job.pop("progress_samples", None)
                job.pop("progress_condition", None)
                job.update(status=status, result=result, error=error, finished_at=timestamp(),
                           live_trust_lost=(status == "failed" and job["context"]["mode"] == "live"
                                            and (self._monitor.unsafe_live_error(error)
                                                 or (error or {}).get("code") == "monitor_untrusted")))
                pre_execution_stop = (job["command"] in commands.LONG_COMMANDS and status == "cancelled"
                                      and (not dispatched or execution_evidence.get("started") is False))
                if job["command"] in commands.LONG_COMMANDS:
                    if pre_execution_stop:
                        execution_evidence["started"] = False
                    if execution_evidence:
                        job["execution_evidence"] = execution_evidence
                    # Never infer the current Fixed/active-mode settings from a script
                    # or workflow. An attempted mutation may have partially succeeded.
                    actions = [step["action"] for step in parameters.get("document", {}).get("steps", [])]
                    job["load_mutation_possible"] = (dispatched and job["context"]["mode"] != "dry-run"
                        and not pre_execution_stop and not commands.pre_execution_csv_failure(error)
                        and (requires_input_on(job["command"], parameters) or any(
                            action.startswith("set-") or action in {"input-on", "input-off"} for action in actions)))
                if "csv_artifact" in job:
                    complete = (status == "completed" and (job["command"] == "trace-start"
                                or (result or {}).get("csv_written") is True))
                    job["csv_artifact"]["status"] = ("complete" if complete else
                        "incomplete" if (error or {}).get("details", {}).get("csv_incomplete") else "not_confirmed")
                generation = job["context"]["context_generation"]
                if job["context"]["mode"] == "live" and generation == self._context["context_generation"]:
                    if job["command"] in ("identify", "system-information"):
                        if status == "completed":
                            self._context.update(detected_model_id=MODEL_ID)
                        else:
                            self._invalidate_identity(generation)
                    elif not pre_execution_stop and self._monitor.unsafe_live_error(error):
                        self._invalidate_identity(generation)
                self._active = None
                self._cancel_event = None
                had_safety = job["context"]["mode"] in self._trace_safety
                self._record_trace_safety(job, status, result, error)
                self._record_protection_safety(job, status, result, error)
                self._record_load_safety(job, status, result, error)
                if had_safety or job["command"].startswith("trace-"):
                    job["trace_safety"] = deepcopy(self._trace_safety.get(job["context"]["mode"]))
                # Keep the historical job's origin separate from the current
                # context safety projection, under the same condition lock.
                job["context_availability"] = {
                    "context_generation": self._context["context_generation"],
                    **self._context_availability(self._context),
                    "trace_safety": deepcopy(self._trace_safety.get(self._context["mode"])),
                    "protection_safety": self._protection_snapshot(self._context),
                    "load_safety": self._load_snapshot(self._context),
                }
                # An old job can finish after a context switch. Only errors
                # from the same device/simulator affect the new monitor; the
                # mode-wide TRACE recovery gate above remains authoritative.
                same_device = (
                    job["context"]["mode"] == self._context["mode"]
                    and resource_identity(job["context"]["resource"]) == resource_identity(self._context["resource"])
                )
                clean_stop = status == "cancelled" and job["command"] in commands.LONG_COMMANDS
                self._monitor.foreground_changed(error if same_device and not clean_stop else None)
                while len(self._jobs) > HISTORY_LIMIT:
                    self._jobs.popitem(last=False)
                self._cv.notify_all()

    def cancel(self, job_id, payload):
        exact_fields(payload, ("context_generation",))
        with self._cv:
            if job_id not in self._jobs:
                raise RequestError(404, "job_not_found", "Job is not available.")
            job = self._jobs[job_id]
            generation = payload["context_generation"]
            if type(generation) is not int:
                raise invalid("Context generation must be an integer.")
            if generation != job["context"]["context_generation"]:
                raise RequestError(409, "stale_context", "Job context does not match.")
            if job_id != self._active or self._cancel_event is None:
                raise RequestError(409, "not_cancellable", "Only an active cancellable job can be stopped.")
            job["cancel_requested"] = True
            self._cancel_event.set()
            self._cv.notify_all()
            return {"ok": True, "job_id": job_id, "cancel_requested": True}

    def subscribe_job(self, job_id):
        # The bounded stream owns a reference until disconnect, even if another
        # tab clears a finished job before the stream sends its terminal snapshot.
        with self._cv:
            if job_id not in self._jobs:
                raise RequestError(404, "job_not_found", "Job is not available.")
            return self._jobs[job_id]

    def stream_snapshot(self, job, previous):
        with self._cv:
            rows = job.get("progress_samples")
            last_index = rows[-1]["sample_index"] if rows else 0
            marker = (job["status"], job.get("cancel_requested"), last_index)
            if marker == previous:
                return marker, None
            snapshot = {key: deepcopy(value) for key, value in job.items() if key != "progress_samples"}
            if rows is not None:
                # Offsets are absolute, including rows evicted during a slow connection.
                first_offset = last_index - len(rows)
                offset = max(first_offset, previous[2]) if previous and previous[0] == job["status"] else first_offset
                snapshot.update(progress_offset=offset, progress_limit=rows.maxlen,
                                progress_samples=deepcopy(list(islice(rows, offset - first_offset, None))))
            return marker, snapshot

    def get(self, job_id, *, include_samples=True):
        with self._cv:
            if job_id not in self._jobs:
                raise RequestError(404, "job_not_found", "Job is not available.")
            job = self._jobs[job_id]
            if not include_samples and job["command"] in commands.WORKFLOW_CSV_COMMANDS:
                # Replay safety evidence without copying historical sample arrays.
                job = dict(job)
                if isinstance(job.get("result"), dict):
                    job["result"] = {k: v for k, v in job["result"].items() if k != "samples"}
                if isinstance(job.get("error"), dict) and isinstance(job["error"].get("details"), dict):
                    job["error"] = {**job["error"], "details": {
                        k: v for k, v in job["error"]["details"].items() if k != "samples"}}
            if "progress_samples" in job:
                rows = job["progress_samples"]
                job = {**job, "progress_samples": list(rows), "progress_limit": rows.maxlen,
                       "progress_offset": rows[0]["sample_index"] - 1 if rows else 0}
            return deepcopy(job)

    def history(self):
        with self._cv:
            return [{k: deepcopy(v) for k, v in job.items()
                     if k not in {"result", "error", "progress_samples", "progress_condition"}}
                    for job in reversed(self._jobs.values())]

    def clear(self):
        with self._cv:
            self._jobs = OrderedDict((key, job) for key, job in self._jobs.items()
                                     if key == self._active)

    def _check_monitor_start(self, generation):
        self._check_generation(generation)
        if self._admission_closed():
            raise RequestError(503, "shutting_down", "Server is stopping.")
        if not self._monitor_context_allowed(self._context):
            raise RequestError(403, "monitor_not_authorized",
                               "Monitor requires Simulate or an explicit LIVE resource.")
        self._check_trace_recovery("monitor", self._context)
        self._check_load_recovery("monitor", self._context)
        if self._monitor.running:
            raise RequestError(409, "busy", "Monitor is already running or stopping.")

    def prepare_monitor_start(self, payload):
        exact_fields(payload, ("context_generation",), ("csv_output",))
        if "csv_output" in payload:
            exact_fields(payload["csv_output"], ("pc_output_dir", "filename"))
        with self._cv:
            self._check_monitor_start(payload["context_generation"])
            return self._monitor_start_revision

    def _check_monitor_start_revision(self, generation, revision):
        self._check_monitor_start(generation)
        if revision != self._monitor_start_revision:
            raise RequestError(409, "stale_context", "Monitor changed; refresh first.")

    def start_monitor(self, payload, *, revision=None):
        if revision is None:
            revision = self.prepare_monitor_start(payload)
        generation = payload["context_generation"]
        target = None
        if "csv_output" in payload:
            output = payload["csv_output"]
            with self._cv:
                self._check_monitor_start_revision(generation, revision)
            # Slow filesystem resolution must not reserve the instrument or
            # block foreground work. Recheck admission and intervening starts.
            try:
                target = csv_path(output["pc_output_dir"], output["filename"], prefix="monitor")
            except ValueError as exc:
                raise invalid(str(exc)) from exc
        with self._cv:
            self._check_monitor_start_revision(generation, revision)
            try:
                self._monitor.start(deepcopy(self._context), csv_target=target)
            except RuntimeError as exc:
                raise RequestError(503, "unavailable", "Monitor is unavailable.") from exc
            self._monitor_start_revision += 1
            return self.monitor_snapshot()

    def stop_monitor(self, payload):
        exact_fields(payload, ("context_generation", "monitor_id"))
        with self._cv:
            self._check_generation(payload["context_generation"])
            snapshot = self._monitor.snapshot(self._context["context_generation"])
            if (not isinstance(payload["monitor_id"], str)
                    or snapshot["monitor_id"] != payload["monitor_id"]):
                raise RequestError(409, "stale_context", "Monitor changed; refresh first.")
            self._monitor_start_revision += 1
            self._monitor.stop()
            return self.monitor_snapshot()

    def monitor_snapshot(self, after=0):
        with self._cv:
            snapshot = self._monitor.snapshot(self._context["context_generation"], after)
            snapshot["protection_safety"] = self._protection_snapshot(self._context)
            return snapshot

    def _admission_closed(self):
        # All admission gates call this under _cv. Do not reopen while a
        # timed-out owned Quit still has foreground or monitor work to drain.
        # If drain ends in a recovery restriction, the existing gates decide
        # what is legal. Other outcomes retain the explicit Quit retry.
        if self._shutdown_timed_out and self._active is None and not self._monitor.running:
            drained = (self._shutdown_capture or {}).get("context")
            # A warning from another mode/resource is not recovery for this drain.
            if (drained is not None and self._protection_key(drained) == self._protection_key(self._context)
                    and (self._recovery_commands(drained) is not None
                         or self._load_recovery(drained) is not None)):
                self._shutdown_timed_out = False
                self._closing = False
        return self._closing

    def _retain_shutdown_faults(self):
        # Retain only bounded, unreported fault categories, not job history.
        capture = self._shutdown_capture or {}
        error = capture.get("error") or {}
        details = error.get("details") or {}
        if error.get("code") == "cleanup_failed" or details.get("cleanup_errors"):
            self._shutdown_faults.add(
                "VISA cleanup failed. Inspect the Job error and independently make the DUT safe "
                "if needed before retrying Quit. No automatic reconnection.")
        if details.get("csv_close_error"):
            self._shutdown_faults.add(
                "TRACE CSV close failed. Inspect the incomplete file before retrying Quit."
                if capture.get("command") == "trace-start" else
                "Job CSV close failed. Inspect the incomplete file before retrying Quit.")

    def shutdown(self, timeout=10.0, *, keep_open=True):
        """Drain owned work; distinguish a timeout from terminal cleanup failure."""
        deadline = monotonic() + timeout
        with self._cv:
            self._closing = True
            self._shutdown_timed_out = False
            self._monitor_start_revision += 1
            if self._monitor.running and self._shutdown_monitor_close_revision is None:
                self._shutdown_monitor_close_revision = self._monitor.csv_close_failure_revision
            self._monitor.stop()
            if self._active is not None:
                # Retain even non-cancellable work across a timeout or history clear.
                # A new recovery job must not overwrite an unreported drain fault.
                active = self._jobs[self._active]
                if active is not self._shutdown_capture:
                    self._retain_shutdown_faults()
                    self._shutdown_capture = active
                if self._cancel_event is not None:
                    self._shutdown_capture["cancel_requested"] = True
                    self._cancel_event.set()
            while self._active is not None or self._monitor.running:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    self._shutdown_timed_out = keep_open
                    return False
                self._cv.wait(remaining)
            self._retain_shutdown_faults()
            self._shutdown_capture = None
            if (self._shutdown_monitor_close_revision is not None and
                    self._monitor.csv_close_failure_revision > self._shutdown_monitor_close_revision):
                self._shutdown_faults.add(
                    "Monitor CSV close failed. Inspect the incomplete file before retrying Quit.")
            self._shutdown_monitor_close_revision = None
            message = None
            if self._trace_safety:
                if any(safety["state"] == "session_untrusted" for safety in self._trace_safety.values()):
                    message = ("TRACE communication or cleanup is untrusted. "
                               "For LIVE, independently make the DUT safe; no automatic recovery.")
                else:
                    message = ("TRACE Feed stop is unconfirmed. Use the original context, "
                               "confirm Input OFF and configure TRACE before retrying Quit.")
            elif self._load_warnings:
                message = ("Sequence or Workflow Input OFF is unconfirmed. Independently make the DUT safe; "
                           "follow the load recovery warning before retrying Quit.")
            # A recovery restriction must not hide any unreported drain fault.
            if self._shutdown_faults:
                message = " ".join(filter(None, [message, *sorted(self._shutdown_faults)]))
                self._shutdown_faults.clear()
            if message and keep_open:
                # The shutdown attempt ended unsuccessfully. Existing recovery
                # gates, not a permanent shutdown gate, control admission.
                self._closing = False
                raise ShutdownIncomplete(message)
        self._executor.shutdown(wait=True)
        if message:
            raise ShutdownIncomplete(message)
        return True

    def shutdown_for_exit(self, *, on_failure=None):
        """Drain a server already exiting; optionally report its terminal fault."""
        logger = logging.getLogger(__name__)
        try:
            while not self.shutdown(keep_open=False):
                logger.error("Shutdown incomplete; waiting for owned work.")
        except ShutdownIncomplete as exc:
            logger.error("Shutdown incomplete: %s", exc)
            if on_failure is not None:
                on_failure(str(exc))
            return False
        return True
