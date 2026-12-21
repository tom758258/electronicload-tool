"""Standalone Core adapter and bundled Common v3 Worker entry points."""

import codecs
import json
import os
import sys
import webbrowser
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from importlib.metadata import version
from io import StringIO
from pathlib import Path
from queue import Queue
from threading import Event, Thread

from electronicload_tool_core.capabilities import capabilities
from electronicload_tool_core.control import (
    CONTROL_COMMANDS, FIXED_RANGE_COMMANDS, LIST_COMMANDS, TRANSIENT_FIELDS,
    TRANSIENT_SETUP_COMMANDS, execute as control_execute, validate_power,
)
from electronicload_tool_core.discovery import discover_resources
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.protection import (
    ARGUMENTS as PROTECTION_ARGUMENTS, COMMANDS as PROTECTION_COMMANDS, execute as protection_execute,
)
from electronicload_tool_core.readonly import ASRL_READONLY_SCOPE, BASIC_MEASUREMENTS, execute as read_execute
from electronicload_tool_core.sequence import COMMAND as SEQUENCE_COMMAND, execute as sequence_execute
from electronicload_tool_core.trace import CONFIG_FIELDS, CSV_FIELDS, TRACE_COMMANDS, execute as trace_execute
from electronicload_tool_core.visa import SerialOptions, product_serial_options
from electronicload_tool_core.workflows import (
    ARGUMENTS as WORKFLOW_ARGUMENTS, COMMANDS as WORKFLOW_COMMANDS, MAX_SAMPLES,
    execute as workflow_execute,
)
from .cli_parser import (
    COMMAND_NAMES, _Parser as _Parser, _current_token as _current_token,
    _workflow_number as _workflow_number, build_parser,
)
from .json_input import decode_decimal_json, decode_unique_json
from .worker import manifest, run_worker
from .worker_client import request as worker_request, wait_ready


class _StdoutDeliveryFailed(BrokenPipeError):
    """Stdout write/flush could not be delivered at the CLI boundary.

    A BrokenPipeError subclass so the Worker's own stdout handling sees
    the failure it already expects, while the CLI boundary can tell it
    apart from a raw BrokenPipeError raised by CSV, VISA or file I/O.
    """


def _silence_failed_stream(stream, original):
    """Point a failed real descriptor at devnull.

    Buffered remainder must not fail again during interpreter shutdown
    and turn the exit code into 120. A replaced stream (tests,
    embedding) owns its descriptor and is left alone.
    """
    if stream is not original:
        return
    try:
        devnull_fd = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull_fd, stream.fileno())
        finally:
            os.close(devnull_fd)
    except (OSError, ValueError):
        pass


class _CliStdout:
    """Stdout wrapper turning delivery failures into _StdoutDeliveryFailed."""

    def __init__(self, stream):
        self._stream = stream
        self._encoder = None
        # argparse swallows OSError from help/version writes; the boundary
        # checks this flag so a swallowed failure still exits 3.
        self.failed = False

    def write(self, text):
        if self._stream is None:  # stdout descriptor closed at startup
            self.failed = True
            raise _StdoutDeliveryFailed("stdout is not available")
        try:
            if self._stream is sys.__stdout__ and self._unbuffered():
                # An unbuffered TextIOWrapper can hide a short raw write
                # (for example a full non-blocking pipe) and still report
                # the full text length. Write the encoded bytes directly
                # so every byte is accounted for; a partial write that
                # cannot continue is a delivery failure, not success.
                self._stream.flush()
                # Keep the encoder across writes so a BOM is emitted only
                # once, even when print writes the newline separately.
                if self._encoder is None:
                    encoder = codecs.getincrementalencoder(self._stream.encoding or "utf-8")
                    self._encoder = encoder(self._stream.errors or "strict")
                data = memoryview(self._encoder.encode(text.replace("\n", os.linesep)))
                while data:
                    written = os.write(self._stream.fileno(), data)
                    if not written:
                        raise BlockingIOError("stdout write was incomplete")
                    data = data[written:]
                return len(text)
            remaining = text
            while remaining:
                written = self._stream.write(remaining)
                if not isinstance(written, int) or isinstance(written, bool) \
                        or not 0 < written <= len(remaining):
                    raise OSError("stdout write was incomplete")
                remaining = remaining[written:]
            return len(text)
        except (OSError, ValueError) as exc:
            # Any stdout delivery failure (closed pipe, full disk, I/O
            # error, short write) is exit 3 without a traceback.
            self.failed = True
            _silence_failed_stream(self._stream, sys.__stdout__)
            raise _StdoutDeliveryFailed(str(exc)) from exc

    def _unbuffered(self):
        buffer = getattr(self._stream, "buffer", None)
        return buffer is not None and getattr(buffer, "raw", buffer) is buffer

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        if self._stream is None:
            # No buffered output can exist; an attempted write already
            # recorded the failure. Workflow Text owns its incomplete
            # handling for a descriptor closed at startup.
            return
        try:
            self._stream.flush()
        except (OSError, ValueError) as exc:
            self.failed = True
            _silence_failed_stream(self._stream, sys.__stdout__)
            raise _StdoutDeliveryFailed(str(exc)) from exc

    def __getattr__(self, name):
        if self._stream is None:
            raise AttributeError(name)
        return getattr(self._stream, name)


class _CliStderr:
    """Stderr wrapper dropping diagnostics after their reader disconnects.

    A stderr failure never overwrites the command's own result.
    """

    def __init__(self, stream):
        self._stream = stream
        self._failed = False

    def write(self, text):
        if self._stream is None:  # stderr descriptor closed at startup
            self._failed = True
        if not self._failed:
            try:
                written = self._stream.write(text)
                if written is None or written < len(text):
                    self._failed = True
                    _silence_failed_stream(self._stream, sys.__stderr__)
                else:
                    return written
            except (OSError, ValueError):
                self._failed = True
                _silence_failed_stream(self._stream, sys.__stderr__)
        return len(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        if self._stream is None:
            self._failed = True
        if not self._failed:
            try:
                self._stream.flush()
            except (OSError, ValueError):
                self._failed = True
                _silence_failed_stream(self._stream, sys.__stderr__)

    def __getattr__(self, name):
        if self._stream is None:
            raise AttributeError(name)
        return getattr(self._stream, name)


_TEXT_DRAIN_SECONDS = 1.0
_TEXT_INCOMPLETE = "Warning: terminal output is incomplete. A successfully written CSV contains all samples.\n"


def _print_workflow_samples(result, *, stream=None, include_samples=True):
    samples = result.get("samples", []) if include_samples else []
    fields = tuple(dict.fromkeys(key for row in samples for key in row))
    if fields:
        print("\t".join(fields), file=stream)
        for row in samples:
            print("\t".join(str(row.get(key, "")) for key in fields), file=stream)
    for key, value in result.items():
        if key != "samples":
            print(f"{key}: {json.dumps(value) if isinstance(value, (list, dict)) else value}", file=stream)


def _emit_error(error: LoadError, command: str | None, mode: str, json_output: bool, *, text_samples=None) -> int:
    if json_output:
        print(json.dumps({"ok": False, "command": command, "mode": mode, "error": error.as_dict()}))
    else:
        stream = StringIO() if text_samples is not None else sys.stderr
        print(f"{error.code}: {error}", file=stream)
        if error.details:
            if command in WORKFLOW_COMMANDS and "samples" in error.details:
                _print_workflow_samples(error.details, stream=stream, include_samples=text_samples is None)
            else:
                print(json.dumps(error.details), file=stream)
        if text_samples is not None:
            warning = _TEXT_INCOMPLETE if text_samples.dropped or text_samples.unavailable else ""
            _write_workflow_text(sys.stderr, warning + stream.getvalue())
    return error.exit_code


def _write_text(stream, text):
    # Workflow Text writes to the real descriptor so a stalled terminal
    # stays off the sampling/CSV paths; unwrap the CLI boundary wrappers.
    while isinstance(stream, (_CliStdout, _CliStderr)):
        stream = stream._stream
    if stream is None:  # descriptor closed at startup
        raise ValueError("terminal output is not available")
    if (stream is sys.__stdout__ or stream is sys.__stderr__) and hasattr(stream, "buffer"):
        # A stalled writer must not hold the buffered stream lock during interpreter shutdown.
        raw = getattr(stream.buffer, "raw", stream.buffer)
        remaining = memoryview(text.replace("\n", os.linesep).encode(stream.encoding, stream.errors))
        while remaining:
            written = raw.write(remaining)
            if not written:
                raise BlockingIOError("Terminal output could not be written.")
            remaining = remaining[written:]
    else:
        written = stream.write(text)
        if written is None or written < len(text):
            raise OSError("Terminal output write was incomplete.")
        stream.flush()


def _write_workflow_text(stream, text):
    written = Event()

    def write():
        try:
            _write_text(stream, text)
        except (OSError, ValueError):
            return
        written.set()

    writer = Thread(target=write, daemon=True)
    writer.start()
    writer.join(_TEXT_DRAIN_SECONDS)
    return written.is_set()


class _TextSampleOutput:
    """Keep a slow terminal off the sampling and CSV paths."""

    def __init__(self, command, arguments, mode):
        quantities = (arguments["metric"],) if command == "measure-until" else tuple(BASIC_MEASUREMENTS)
        if command == "cc-timed-load" and mode == "live" and "interval_s" not in arguments:
            quantities = ("current",)
        self.fields = ("sample_index", "elapsed_s", *(BASIC_MEASUREMENTS[item][0] for item in quantities))
        if command == "cc-discharge":
            self.fields += ("capacity_ah",)
        self.stream = sys.stdout
        self.queue = Queue(maxsize=MAX_SAMPLES + 1)  # Reserve one slot for the close sentinel.
        self.abort = Event()
        self.dropped = self.unavailable = False
        self.thread = Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        header = "\t".join(self.fields) + "\n"
        while not self.abort.is_set() and (row := self.queue.get()) is not None:
            try:
                _write_text(self.stream, header + "\t".join(str(row.get(key, "")) for key in self.fields) + "\n")
                header = ""
            except (OSError, ValueError):
                self.unavailable = True
                return

    def publish(self, row):
        if self.unavailable:
            return
        # There is one publisher. The writer can only free slots between these calls.
        if self.queue.qsize() >= MAX_SAMPLES:
            self.dropped = True
        else:
            self.queue.put_nowait(row)

    def close(self):
        self.queue.put_nowait(None)
        drained = False
        try:
            self.thread.join(_TEXT_DRAIN_SECONDS)
            drained = not self.thread.is_alive()
        finally:
            if not drained:
                self.unavailable = True
                self.abort.set()


def main(argv: list[str] | None = None, **kwargs) -> int:
    """CLI output boundary: stdout delivery failure is exit 3.

    Covers JSON, text, Manifest, Capabilities, Help and Version output,
    including the final flush. Stderr failure alone keeps the original
    result. Workflow Text keeps its own non-blocking incomplete-output
    handling inside _main and does not reach this boundary as a failure.
    """
    stdout = _CliStdout(sys.stdout)
    stderr = _CliStderr(sys.stderr)
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = _main(argv, **kwargs)
            except SystemExit:
                # Help/Version/parser exits: flush so a buffered delivery
                # failure still becomes exit 3 instead of exit 120. The
                # flag also catches failures argparse swallowed from an
                # unbuffered write.
                try:
                    stdout.flush()
                except _StdoutDeliveryFailed:
                    pass
                if stdout.failed:
                    raise _StdoutDeliveryFailed("stdout output failed")
                raise
            stdout.flush()
            stderr.flush()
            if stdout.failed:
                raise _StdoutDeliveryFailed("stdout output failed")
            return code
    except _StdoutDeliveryFailed:
        try:
            print("error: stdout output failed", file=stderr, flush=True)
        except OSError:
            pass
        return 3


def _main(argv: list[str] | None = None, *, timer_on_write_started: Callable[[int], None] | None = None,
          workflow_on_write_started: Callable[[int], None] | None = None, contributor_stop=None,
          workflow_powered_observation=None) -> int:
    text_samples = None
    argv = list(sys.argv[1:] if argv is None else argv)
    json_output = ("--json" in argv or
                   (argv and argv[0] in (SEQUENCE_COMMAND, *WORKFLOW_COMMANDS)
                    and not {"--help", "-h", "--text"}.intersection(argv)))
    mode = "dry-run" if "--dry-run" in argv else "simulate" if "--simulate" in argv else "live"
    command = argv[0] if argv and argv[0] in COMMAND_NAMES else None
    if command == "capabilities":
        mode = "dry-run"  # Offline introspection, not a LIVE request.
    parser = build_parser(json_errors=json_output)
    try:
        if json_output and any(flag in argv for flag in ("--help", "-h", "--version")):
            raise LoadError("argument_error", "Request help or version separately from --json.")
        args = parser.parse_args(argv)
        if getattr(args, "text", False) and args.json:
            raise LoadError("argument_error", "--text and --json are mutually exclusive.")
        if args.command is None:
            parser.print_help()
            return 0
        if args.command == "user-guide":
            guide = Path(__file__).resolve().parent / "help" / (
                "cli.zh-TW.html" if args.lang == "zh-TW" else "cli.html")
            try:
                if guide.is_file() and webbrowser.open_new_tab(guide.as_uri()):
                    return 0
            except (OSError, webbrowser.Error):
                pass
            raise LoadError("guide_unavailable", f"Could not open CLI Help; open manually: {guide}", 3)
        if args.command == "capabilities":
            profile = capabilities(args.model)
            payload = {"event": "capabilities", "schema_version": 2, **profile}
            print(json.dumps(payload, allow_nan=False, indent=None if args.json else 2))
            return 0
        if args.command == "manifest":
            print(json.dumps(manifest(version("electronicload-tool")), allow_nan=False))
            return 0
        if args.command == "worker":
            if not 0 <= args.control_port <= 65535:
                raise LoadError("argument_error", "Worker port must be 0-65535.")
            return run_worker(mode=args.mode, resource=args.resource,
                              backend=args.backend,
                              allow_input_on=args.allow_input_on,
                              port=args.control_port)
        if args.command in ("send-command", "status", "stop", "wait-ready"):
            if args.command == "wait-ready":
                status = wait_ready(args.url, args.wait_timeout_ms)
                print(json.dumps(status, allow_nan=False))
                return 0
            if args.command == "send-command":
                try:
                    # First parse rejects duplicate fields at every level,
                    # matching the Worker; original numeric tokens are
                    # still forwarded verbatim below where required.
                    arguments = (decode_decimal_json(args.arguments_json)
                                 if args.worker_command in (*LIST_COMMANDS, *TRACE_COMMANDS,
                                                            *PROTECTION_COMMANDS, "trigger-configure",
                                                            SEQUENCE_COMMAND, *WORKFLOW_COMMANDS)
                                 else decode_unique_json(args.arguments_json))
                    context = decode_unique_json(args.context_json)
                except (ValueError, UnicodeError, RecursionError) as exc:
                    raise LoadError("argument_error", "Worker request JSON is invalid.") from exc
                # Validate CW before forwarding a float-rounded JSON number to the Worker.
                if args.worker_command == "set-cw" and isinstance(arguments, dict):
                    if type(arguments.get("power")) is float:
                        power = json.loads(args.arguments_json, parse_float=str)["power"]
                        arguments["power"] = float(validate_power(power))
                body = {"schema_version": 3, "command": args.worker_command,
                        "arguments": arguments, "context": context}
                if args.job_id is not None:
                    body["job_id"] = args.job_id
                if args.worker_command in {*FIXED_RANGE_COMMANDS, *TRANSIENT_SETUP_COMMANDS,
                                           *LIST_COMMANDS, *TRACE_COMMANDS, *PROTECTION_COMMANDS,
                                           "set-von", "trigger-configure", SEQUENCE_COMMAND,
                                           *WORKFLOW_COMMANDS}:
                    # Forward original numeric tokens; Core in the Worker validates them.
                    # Parsing above already guarantees a complete JSON value.
                    del body["arguments"]
                    body = (json.dumps(body)[:-1] + ',"arguments":'
                            + args.arguments_json + '}').encode("utf-8")
                url_path = "/command"
            elif args.command == "stop":
                body = {"schema_version": 3}
                url_path = "/stop"
            else:
                body = None
                url_path = "/status"
            code, response = worker_request(args.url, url_path, body)
            print(json.dumps(response, allow_nan=False))
            return 0 if 200 <= code < 300 else 2 if code in (400, 409, 429) else 3
        serial = {name.removeprefix("serial_"): value for name, value in vars(args).items()
                  if name.startswith("serial_")}
        asrl = (SerialOptions(**serial) if getattr(args, "validation_connection", None) == "asrl"
                else None)
        scope = getattr(args, "hardware_validation", None)
        if serial and asrl is None and scope != ASRL_READONLY_SCOPE:
            raise LoadError("argument_error", "Serial options require ASRL contributor validation.")
        if args.command == "list-resources":
            # Leave room within the Orchestrator 60 s subprocess deadline for an
            # in-flight USB probe (open/write/read), cleanup, and JSON output.
            result = (discover_resources(live_only=True, include_asrl=True, probe_budget_s=35.0)
                      if args.live_only else discover_resources(live_only=False))
        elif args.command == SEQUENCE_COMMAND:
            try:
                document = decode_decimal_json(Path(args.file).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, RecursionError) as exc:
                raise LoadError("argument_error", "Cannot read a valid Sequence JSON document.") from exc
            result = sequence_execute(document, mode=mode, model_id=args.model,
                                      backend=args.backend, resource=args.resource,
                                      confirmed=args.confirm,
                                      hardware_validation=args.hardware_validation, asrl=asrl)
            args.json = True
        elif args.command in WORKFLOW_COMMANDS:
            required, optional = WORKFLOW_ARGUMENTS[args.command]
            arguments = {field: getattr(args, field) for field in (*required, *optional)
                         if hasattr(args, field)}
            if args.text and mode != "dry-run":
                text_samples = _TextSampleOutput(args.command, arguments, mode)
            try:
                result = workflow_execute(args.command, mode=mode, model_id=args.model,
                                          backend=args.backend, resource=args.resource, arguments=arguments,
                                          hardware_validation=scope, asrl=asrl, stop=contributor_stop,
                                          on_write_started=workflow_on_write_started,
                                          **({"on_sample": text_samples.publish} if text_samples else {}),
                                          powered_observation=workflow_powered_observation)
            finally:
                if text_samples is not None:
                    text_samples.close()
            args.json = not args.text
        elif args.command in PROTECTION_COMMANDS:
            fields = PROTECTION_ARGUMENTS[args.command]
            arguments = {key: value for key, value in vars(args).items() if key in fields}
            if "software_current_enabled" in arguments:
                arguments["software_current_enabled"] = arguments["software_current_enabled"] == "on"
            result = protection_execute(
                args.command, mode=mode, resource=args.resource, backend=args.backend, model_id=args.model,
                arguments=arguments, hardware_validation=args.hardware_validation == "protection",
                snapshot=getattr(args, "validation_snapshot", False),
                asrl=asrl,
            )
        elif args.command in TRACE_COMMANDS:
            fields = CONFIG_FIELDS if args.command == "trace-configure" else CSV_FIELDS
            result = trace_execute(args.command, mode=mode, resource=args.resource,
                                   backend=args.backend, model_id=args.model,
                                   hardware_validation=args.hardware_validation, asrl=asrl,
                                   arguments={key: value for key, value in vars(args).items()
                                              if key in fields})
        elif args.command in CONTROL_COMMANDS:
            list_configuration = None
            if args.command == "set-list-cc":
                try:
                    data = (Path(args.file).read_text(encoding="utf-8-sig")
                            if args.file is not None else args.arguments_json)
                    list_configuration = decode_decimal_json(data)
                except (OSError, ValueError, UnicodeError, RecursionError) as exc:
                    raise LoadError("argument_error", "Cannot read a valid LIST JSON configuration.") from exc
            validation_settings = None
            if getattr(args, "validation_settings_json", None) is not None:
                try:
                    validation_settings = (decode_decimal_json(args.validation_settings_json)
                                           if args.hardware_validation == "trigger" else
                                           json.loads(args.validation_settings_json, parse_float=Decimal))
                except (ValueError, UnicodeError) as exc:
                    raise LoadError("argument_error", "Validation settings JSON is invalid.") from exc
                if not isinstance(validation_settings, dict):
                    raise LoadError("argument_error", "Validation settings must be an object.")
            result = control_execute(
                args.command, mode=mode, resource=args.resource, backend=args.backend,
                model_id=args.model,
                current=getattr(args, "current", None),
                voltage=getattr(args, "voltage", None),
                resistance=getattr(args, "resistance", None),
                vdrop=getattr(args, "vdrop", None),
                power=getattr(args, "power", None),
                range_name=(None if args.command in TRANSIENT_SETUP_COMMANDS
                            else getattr(args, "range", None)),
                confirmed=getattr(args, "confirm", False),
                validation=args.validation_allow_pending_live_support,
                hardware_validation=getattr(args, "hardware_validation", None),
                validation_settings=validation_settings,
                transient={key: value for key, value in vars(args).items()
                           if key in TRANSIENT_FIELDS} if args.command in TRANSIENT_SETUP_COMMANDS else None,
                list_configuration=list_configuration,
                slot=getattr(args, "slot", None),
                rise_slew=getattr(args, "rise_slew", None) if args.command == "set-cc" else None,
                fall_slew=getattr(args, "fall_slew", None) if args.command == "set-cc" else None,
                latch=getattr(args, "latch", None),
                seconds=getattr(args, "seconds", None),
                count=getattr(args, "count", None),
                trigger_source=getattr(args, "source", None),
                trigger_interval=getattr(args, "interval_s", None),
                timer_on_write_started=timer_on_write_started,
                asrl=asrl,
            )
        else:
            result = read_execute(args.command, mode=mode, resource=args.resource,
                                  backend=args.backend, model_id=args.model,
                                  validation=args.validation_allow_pending_live_support,
                                  metric=getattr(args, "metric", None),
                                  all_errors=getattr(args, "all", False),
                                  hardware_validation=getattr(args, "hardware_validation", None),
                                  serial_options=SerialOptions(**serial) if serial and asrl is None else None,
                                  asrl=asrl, standalone_cli=True)
    except LoadError as exc:
        return _emit_error(exc, command, mode, json_output, text_samples=text_samples)
    except KeyboardInterrupt:
        return _emit_error(LoadError("interrupted", "Request interrupted.", 3),
                           command, mode, json_output, text_samples=text_samples)
    if asrl is not None:
        result = {**result, "transport": "asrl", "validation_only": True}
    elif scope is None and product_serial_options(getattr(args, "resource", None), mode) is not None:
        result = {**result, "transport": "asrl"}
    if (args.command == "identify" and result.get("product_supported") is True
            and result.get("transport") == "asrl"):
        # USB resource names can embed the serial number omitted by Identify.
        result["resource"] = args.resource
    if text_samples is not None:
        summary = StringIO()
        print(f"{args.command} ({mode})", file=summary)
        _print_workflow_samples(result, stream=summary, include_samples=False)
        output = summary.getvalue()
        if text_samples.unavailable or not _write_workflow_text(sys.stdout, output):
            _write_workflow_text(sys.stderr, _TEXT_INCOMPLETE + output)
        elif text_samples.dropped:
            _write_workflow_text(sys.stderr, _TEXT_INCOMPLETE)
    elif args.json:
        payload = {"ok": True, "command": args.command, "mode": mode, "result": result}
        if args.command != "list-resources":
            payload["model_id"] = args.model
        print(json.dumps(payload, allow_nan=False))
    elif args.command == "list-resources":
        print("Live resources:" if result["live_only"] else "Resources:")
        incomplete = any(item["code"] == "discovery_budget_exhausted" for item in result.get("probe_errors", []))
        if not result["resources"] and not incomplete:
            print("  No live resources found" if result["live_only"] else "  <none>")
        for item in result["resources"]:
            print(f"  {item['resource']}")
            if "idn" in item:
                print(f"    IDN: {item['idn']}")
        if incomplete:
            print("Scan incomplete: time budget exhausted; some resources were not probed.")
    else:
        print(f"{args.command} ({mode})")
        if args.command == "measure" and mode != "dry-run":
            print(f"Voltage: {result['voltage_v']:g} V")
            print(f"Current: {result['current_a']:g} A")
            print(f"Power: {result['power_w']:g} W")
        elif args.command in WORKFLOW_COMMANDS:
            _print_workflow_samples(result)
        else:
            for key, value in result.items():
                print(f"{key}: {json.dumps(value) if isinstance(value, (list, dict)) else value}")
    return 0
