"""Internal Python entry point for the PowerShell validation runner."""

import argparse
import json
import sys

from electronicload_tool_cli.cli import _current_token, _emit_error, _Parser, _workflow_number
from electronicload_tool_cli.json_input import decode_decimal_json
from electronicload_tool_core.control import FIXED_RANGE_CHOICES
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID
from electronicload_tool_core.protection import TRIALS as PROTECTION_TRIALS
from electronicload_tool_core.visa import SERIAL_CHOICES, SerialOptions

from .contributor_settings import COMMAND as SETTINGS_COMMAND, TRIALS as SETTINGS_TRIALS, execute as settings_execute
from .powered_validation import execute_protection_trial, observe_input_timer
from .trigger_observation import TRIGGER_OBSERVATION_COMMAND, execute_trigger_fixed_cc, execute_trigger_observation


def _show_settings_baseline(settings):
    print("Settings recovery baseline (private):", json.dumps(settings, default=str), file=sys.stderr, flush=True)


def main(argv=None, *, contributor_stop=None, settings_on_baseline=_show_settings_baseline):
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = (TRIGGER_OBSERVATION_COMMAND, SETTINGS_COMMAND, "input-timer-status", "input-on", "set-cc")
    command = argv[0] if argv and argv[0] in commands else None
    mode = "dry-run" if "--dry-run" in argv else "simulate" if "--simulate" in argv else "live"
    json_output = "--json" in argv
    parser = _Parser(prog="live-cli-check", allow_abbrev=False)
    parser.json_errors = json_output
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in commands:
        sub = subparsers.add_parser(name, allow_abbrev=False)
        sub.json_errors = json_output
        modes = sub.add_mutually_exclusive_group()
        modes.add_argument("--dry-run", action="store_true")
        modes.add_argument("--simulate", action="store_true")
        sub.add_argument("--resource", help="Explicit USB INSTR or ASRL INSTR (RS-232).")
        sub.add_argument("--backend", default="system")
        sub.add_argument("--model", default=MODEL_ID)
        sub.add_argument("--json", action="store_true")
        sub.add_argument("--validation-connection", choices=("asrl",),
                         help="Use explicit ASRL INSTR for standalone contributor validation.")
        sub.add_argument("--serial-baud-rate", type=int, default=argparse.SUPPRESS)
        sub.add_argument("--serial-data-bits", type=int, default=argparse.SUPPRESS)
        for field, choices in SERIAL_CHOICES.items():
            sub.add_argument("--serial-" + field.replace("_", "-"), choices=tuple(choices),
                             default=argparse.SUPPRESS)
        if name == "set-cc":
            sub.add_argument("--hardware-validation", choices=("trigger",), required=True)
            sub.add_argument("--current", required=True, type=_current_token)
            sub.add_argument("--range", required=True, choices=FIXED_RANGE_CHOICES)
            sub.add_argument("--validation-settings-json", required=True)
            continue
        if name == TRIGGER_OBSERVATION_COMMAND:
            sub.add_argument("--hardware-validation", choices=("trigger",), required=True)
            sub.add_argument("--validation-settings-json", required=True)
            sub.add_argument("--observation-seconds", type=int, required=True)
            sub.add_argument("--deadline-ns", type=int, help=argparse.SUPPRESS)
            sub.add_argument("--confirm", action="store_true")
            continue
        if name == SETTINGS_COMMAND:
            sub.add_argument("--deadline-ns", type=int, help=argparse.SUPPRESS)
            sub.add_argument("--trial", required=True, choices=SETTINGS_TRIALS)
            sub.add_argument("--origin-function", choices=("CC", "CV", "CR", "CW"), help=argparse.SUPPRESS)
            sub.add_argument("--readback-trial", action="store_true",
                             help="Use the explicitly authorized automatic Readback procedure.")
            sub.add_argument("--slot", type=int, help="Explicit scratch slot to overwrite for the LIST trial.")
            sub.add_argument("--previous-slot-width", type=_workflow_number,
                             help="Previously verified first-step width in seconds for that scratch slot.")
            sub.add_argument("--confirm-isolated", action="store_true",
                             help="Confirm source and DUT isolation, Input OFF, and permission to overwrite the specified slot.")
            continue
        if name == "input-timer-status":
            sub.add_argument("--hardware-validation", choices=("input-timer",), required=True)
            sub.add_argument("--validation-settings-json", required=True)
        elif name == "input-on":
            sub.add_argument("--hardware-validation", choices=("protection",), required=True)
            sub.add_argument("--protection-trial", choices=tuple(PROTECTION_TRIALS), required=True)
            sub.add_argument("--confirm", action="store_true")
    try:
        if json_output and any(flag in argv for flag in ("--help", "-h", "--version")):
            raise LoadError("argument_error", "Request help or version separately from --json.")
        args = parser.parse_args(argv)
        serial = {name.removeprefix("serial_"): value for name, value in vars(args).items()
                  if name.startswith("serial_")}
        asrl = SerialOptions(**serial) if args.validation_connection == "asrl" else None
        if serial and asrl is None:
            raise LoadError("argument_error", "Serial options require ASRL contributor validation.")
        if args.command == "set-cc":
            try:
                expected = decode_decimal_json(args.validation_settings_json)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise LoadError("argument_error", "Validation settings JSON is invalid.") from exc
            result = execute_trigger_fixed_cc(
                mode=mode, resource=args.resource, backend=args.backend, model_id=args.model,
                current=args.current, range_name=args.range, expected=expected, stop=contributor_stop,
                asrl=asrl, on_baseline=settings_on_baseline,
            )
        elif args.command == TRIGGER_OBSERVATION_COMMAND:
            try:
                expected = decode_decimal_json(args.validation_settings_json)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise LoadError("argument_error", "Trigger observation JSON is invalid.") from exc
            result = execute_trigger_observation(
                mode=mode, resource=args.resource, backend=args.backend, model_id=args.model,
                expected=expected, seconds=args.observation_seconds, confirmed=args.confirm,
                deadline_ns=args.deadline_ns, asrl=asrl,
                on_external_ready=lambda: print("Trigger capture ready: apply external pulse now.",
                                                file=sys.stderr, flush=True),
            )
        elif args.command == SETTINGS_COMMAND:
            result = settings_execute(args.trial, mode=mode, model_id=args.model, backend=args.backend,
                                      resource=args.resource, confirmed=args.confirm_isolated, slot=args.slot,
                                      previous_slot_width=args.previous_slot_width, asrl=asrl, stop=contributor_stop,
                                      on_baseline=settings_on_baseline, readback_trial=args.readback_trial,
                                      deadline_ns=args.deadline_ns, origin_function=args.origin_function)
        elif args.command == "input-timer-status":
            try:
                expected = json.loads(args.validation_settings_json)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise LoadError("argument_error", "Validation settings JSON is invalid.") from exc
            result = observe_input_timer(expected, mode=mode, resource=args.resource, backend=args.backend,
                                         model_id=args.model, asrl=asrl, stop=contributor_stop)
        else:
            result = execute_protection_trial(
                args.protection_trial, mode=mode, resource=args.resource, backend=args.backend,
                model_id=args.model, confirmed=args.confirm, asrl=asrl, stop=contributor_stop,
            )
    except LoadError as exc:
        return _emit_error(exc, command, mode, json_output)
    except KeyboardInterrupt:
        return _emit_error(LoadError("interrupted", "Request interrupted.", 3), command, mode, json_output)
    if asrl is not None:
        result = {**result, "transport": "asrl", "validation_only": True}
    if json_output:
        print(json.dumps({"ok": True, "command": command, "mode": mode,
                          "model_id": args.model, "result": result}, allow_nan=False))
    else:
        print(f"{command} ({mode})")
        for key, value in result.items():
            print(f"  {key}: {value}")
    return 0
