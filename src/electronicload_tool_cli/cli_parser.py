"""Command and argument definitions for the Electronic Load Tool CLI."""

import argparse
from decimal import Decimal, InvalidOperation
from importlib.metadata import version

from electronicload_tool_core.control import (
    AUXILIARY_COMMANDS, AVERAGE_COMMANDS, CONTROL_COMMANDS, CR_COMMANDS,
    FIXED_RANGE_CHOICES, LIST_COMMANDS, MEASUREMENT_VALIDATION_SCOPE, TRANSIENT_SETUP_COMMANDS,
)
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID
from electronicload_tool_core.protection import (
    COMMANDS as PROTECTION_COMMANDS, DEFAULTS as PROTECTION_DEFAULTS, LIMITS as PROTECTION_LIMITS,
)
from electronicload_tool_core.readback import (
    COMMANDS as READBACK_COMMANDS, CONTROL_STATUS_COMMANDS, SCOPE as READBACK_SCOPE,
)
from electronicload_tool_core.readonly import (
    ASRL_READONLY_COMMANDS, ASRL_READONLY_SCOPE, BASIC_MEASUREMENTS, COMMANDS, ERROR_QUEUE_COMMAND,
    MAX_ERROR_READS, NATIVE_MEASUREMENTS, SYSTEM_QUERIES,
)
from electronicload_tool_core.sequence import COMMAND as SEQUENCE_COMMAND
from electronicload_tool_core.trace import SAMPLE_FIELDS, TRACE_COMMANDS
from electronicload_tool_core.trigger import TRIGGER_SOURCES
from electronicload_tool_core.visa import SERIAL_CHOICES
from electronicload_tool_core.workflows import (
    ARGUMENTS as WORKFLOW_ARGUMENTS, COMMANDS as WORKFLOW_COMMANDS, CONTRIBUTOR_SCOPE,
    MAX_INTERVAL, MAX_MATCH_RATIO, MAX_MEASUREMENT_SAMPLES, MAX_RETAINED_MEASUREMENT_SAMPLES,
    MAX_SAMPLES, MAX_WINDOW_SIZE, MEASUREMENT_COMMANDS, MIN_INTERVAL, OPERATORS, INPUT_CONTROLS,
    measurement_options,
)

COMMAND_NAMES = (
    *COMMANDS, *CONTROL_COMMANDS, *TRACE_COMMANDS, *PROTECTION_COMMANDS, SEQUENCE_COMMAND,
    *WORKFLOW_COMMANDS, "list-resources", "capabilities", "manifest", "worker",
    "send-command", "status", "stop", "wait-ready", "user-guide",
)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        if self.json_errors:
            raise LoadError("argument_error", message)
        super().error(message)


def _current_token(value: str) -> str:
    # Retain the parser's numeric syntax check without rounding the setpoint.
    try:
        float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Current must be numeric.") from exc
    return value


def _workflow_number(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Expected a number.") from exc


def build_parser(*, json_errors):
    parser = _Parser(
        prog="electronicload-tool",
        description=("Electronic Load Tool with Fixed, Transient, LIST CC, Software Sequence, "
                     "measurement workflows and Worker v3. LIVE support depends on exact Core scope."),
        allow_abbrev=False,
    )
    parser.json_errors = json_errors
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {version('electronicload-tool')}")
    subparsers = parser.add_subparsers(dest="command")
    for name in COMMAND_NAMES:
        description = ("Read and remove the next entry from the instrument's SCPI Error Queue."
                       if name == ERROR_QUEUE_COMMAND else None)
        if name in WORKFLOW_COMMANDS:
            description = "Use --simulate to run or --dry-run to preview. Results are JSON by default; use --text for a table."
            if name == "measure-log":
                description += " Use exactly one of --count, --duration-s or --manual-stop."
            retained = MAX_RETAINED_MEASUREMENT_SAMPLES if name in MEASUREMENT_COMMANDS else MAX_SAMPLES
            description += f" At most {retained:,} measurement samples are retained."
        sub = subparsers.add_parser(name, allow_abbrev=False, description=description)
        sub.json_errors = json_errors
        if name == "list-resources":
            sub.add_argument("--live-only", action="store_true", help="Probe USB INSTR via *IDN?.")
            sub.add_argument("--include-asrl", action="store_true",
                             help="With --live-only, also probe ASRL INSTR using Product serial defaults.")
            sub.add_argument("--json", action="store_true")
            continue
        if name == "user-guide":
            sub.add_argument("--lang", choices=("en", "zh-TW"), default="en")
            continue
        if name == "capabilities":
            sub.add_argument("--model")
            sub.add_argument("--json", action="store_true")
            continue
        if name == "manifest":
            sub.add_argument("--json", action="store_true")
            continue
        if name in ("send-command", "status", "stop", "wait-ready"):
            sub.add_argument("--url", required=True)
            sub.add_argument("--json", action="store_true")
            if name == "send-command":
                sub.add_argument("--worker-command", required=True)
                sub.add_argument("--arguments-json", default="{}")
                sub.add_argument("--context-json", required=True)
                sub.add_argument("--job-id")
            if name == "wait-ready":
                sub.add_argument("--wait-timeout-ms", type=int, default=10000)
            continue
        if name == "worker":
            sub.add_argument("--mode", choices=("simulate", "live"), default="simulate")
            sub.add_argument("--resource")
            sub.add_argument("--backend", default="system")
            sub.add_argument("--allow-input-on", action="store_true")
            sub.add_argument("--control-port", type=int, default=0)
            continue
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
        if name in NATIVE_MEASUREMENTS or name == "set-average" or name in WORKFLOW_COMMANDS:
            scope = CONTRIBUTOR_SCOPE if name in WORKFLOW_COMMANDS else MEASUREMENT_VALIDATION_SCOPE
            sub.add_argument("--hardware-validation", choices=(scope,),
                             help="Explicit CLI-only contributor hardware validation.")
        if name in WORKFLOW_COMMANDS:
            sub.add_argument("--text", action="store_true", help="Print a human-readable measurement table.")
            required, optional = WORKFLOW_ARGUMENTS[name]
            choices = {"metric": tuple(BASIC_MEASUREMENTS), "operator": tuple(OPERATORS),
                       "range": FIXED_RANGE_CHOICES, "input_control": INPUT_CONTROLS}
            types = {"count": int, "window_size": int, "match_ratio": int, "csv": str,
                     **dict.fromkeys(choices, str)}
            workflow_help = {
                "count": f"Number of samples (1 to {MAX_MEASUREMENT_SAMPLES:,}; "
                         f"up to {measurement_options(name).get('restricted_max_samples', MAX_SAMPLES):,} with Input ON in Product LIVE).",
                "window_size": f"Number of recent samples evaluated together (1 to {MAX_WINDOW_SIZE:,}; default 1).",
                "match_ratio": f"Minimum percentage of a full window meeting the threshold (1 to {MAX_MATCH_RATIO}; default 100).",
                "interval_s": f"Sampling interval in seconds ({MIN_INTERVAL} to {MAX_INTERVAL}).",
                "duration_s": "Duration in seconds (positive and finite, with no fixed maximum).",
                "timeout_s": ("Timeout in seconds (positive and finite); optional in Product LIVE within the exact Core scope."
                              if name == "measure-until" else
                              "Timeout in seconds (positive and finite, with no fixed maximum)."),
            }
            for field in (*required, *optional):
                if field == "confirm_input_on":
                    sub.add_argument("--confirm", dest=field, action="store_true",
                                     help="Confirm Input ON and, for LIVE, suitable source, DUT and independent hardware cutoff.")
                elif field == "manual_stop":
                    sub.add_argument("--manual-stop", action="store_true", default=argparse.SUPPRESS,
                                     help="Measure until stopped, an error occurs or the sample limit is reached. "
                                          "Product LIVE support depends on exact Core scope and applicable Input control checks.")
                else:
                    sub.add_argument("--" + field.replace("_", "-"), required=field in required,
                                     default=argparse.SUPPRESS, choices=choices.get(field),
                                     type=types.get(field, _workflow_number), help=workflow_help.get(field))
            continue
        sub.add_argument("--validation-allow-pending-live-support", action="store_true",
                         help=argparse.SUPPRESS)
        if name in ASRL_READONLY_COMMANDS:
            sub.add_argument("--hardware-validation", choices=(ASRL_READONLY_SCOPE,),
                             help="Explicit CLI-only IT8812C ASRL read-only validation.")
        if name == SEQUENCE_COMMAND:
            sub.add_argument("--file", required=True, help="UTF-8 Software Sequence JSON document.")
            sub.add_argument("--hardware-validation", choices=(SEQUENCE_COMMAND,),
                             help="Explicit CLI-only IT8812C contributor hardware validation.")
        if name in NATIVE_MEASUREMENTS:
            sub.add_argument("--metric", choices=tuple(NATIVE_MEASUREMENTS[name]))
        if name in SYSTEM_QUERIES:
            sub.add_argument("--hardware-validation", choices=("system-query",),
                             help="Explicit CLI-only IT8812C contributor validation.")
        if name == ERROR_QUEUE_COMMAND:
            sub.add_argument("--all", action="store_true",
                             help=f"Remove entries until empty is confirmed or {MAX_ERROR_READS} reads are made.")
        if name in READBACK_COMMANDS or (name in CONTROL_STATUS_COMMANDS and name != "transient-status"):
            sub.add_argument("--hardware-validation", choices=(READBACK_SCOPE,),
                             help="Explicit CLI-only contributor hardware validation.")
        elif name in CONTROL_COMMANDS and name not in (*LIST_COMMANDS, *AUXILIARY_COMMANDS,
                                                       *AVERAGE_COMMANDS):
            sub.add_argument("--hardware-validation", choices=("input-timer", "cv", "cr", "cw", "transient-cc",
                                                               "transient-cv", "transient-cr", "transient-cw",
                                                               "cr-led", "current-slow-rise", "trigger",
                                                               *((READBACK_SCOPE,) if name == "transient-status" else ())),
                             help="Explicit contributor hardware-validation scope; not Product LIVE.")
            if name != "input-timer-status":
                sub.add_argument("--validation-settings-json",
                                 help="Expected complete setup for validation enable, ON and trigger.")
        elif name in {"set-list-cc", "list-trigger", "list-exit"}:
            sub.add_argument("--hardware-validation", choices=("trigger",),
                             help="Explicit CLI-only Trigger hardware validation.")
            if name == "list-trigger":
                sub.add_argument("--validation-settings-json", help="Expected LIST and Trigger Setup.")
        if name in TRACE_COMMANDS:
            sub.add_argument("--hardware-validation", choices=("trace",),
                             help="Explicit CLI-only IT8812C TRACE hardware validation; not Product LIVE.")
        if name in PROTECTION_COMMANDS:
            sub.add_argument("--hardware-validation", choices=("protection",),
                             help="Explicit CLI-only IT8812C contributor validation.")
        if name == "protection-status":
            sub.add_argument("--events", action="store_true", default=argparse.SUPPRESS,
                             help="Read and consume the Questionable Event register.")
            sub.add_argument("--validation-snapshot", action="store_true",
                             help="Verify Fixed CC readiness and include its settings for restoration.")
        elif name == "protection-set":
            sub.add_argument("--software-current-enabled", choices=("on", "off"), default=argparse.SUPPRESS)
            for field in PROTECTION_LIMITS:
                sub.add_argument("--" + field.replace("_", "-"), default=argparse.SUPPRESS,
                                 help="Seconds" if field.endswith("delay") else
                                 "Amperes" if "current" in field else "Watts")
            sub.add_argument("--restore-defaults", choices=tuple(PROTECTION_DEFAULTS),
                             default=argparse.SUPPRESS)
        if name in {"protection-set", "protection-clear", "input-on", SEQUENCE_COMMAND}:
            sub.add_argument("--confirm", action="store_true")
        if name == "trace-configure":
            sub.add_argument("--source", required=True, choices=tuple(SAMPLE_FIELDS))
            sub.add_argument("--points", required=True, type=int)
            sub.add_argument("--interval-s", required=True, help="Capture interval in seconds.")
        elif name == "trace-start":
            sub.add_argument("--csv", default=argparse.SUPPRESS, help="Create a new CSV at this path.")
            sub.add_argument("--csv-format", choices=("data", "full"), default=argparse.SUPPRESS)
            sub.add_argument("--csv-time-columns", default=argparse.SUPPRESS, metavar="elapsed,delta")
        elif name == "set-average":
            sub.add_argument("--count", required=True, type=int, help="Integer average count, 2 through 16.")
            sub.add_argument("--confirm", action="store_true",
                             help="Confirm a contributor hardware Average change.")
        elif name == "set-input-timer":
            sub.add_argument("--seconds", required=True, type=int, help="Integer seconds, 1 through 60000.")
        elif name == "trigger-configure":
            sub.add_argument("--source", required=True, type=str.upper, choices=TRIGGER_SOURCES)
            sub.add_argument("--interval-s", help="Trigger Timer interval in seconds.")
        elif name == "set-cc":
            sub.add_argument("--current", required=True, type=_current_token)
            sub.add_argument("--range", required=True, choices=FIXED_RANGE_CHOICES)
            sub.add_argument("--rise-slew", help="Rising slew in A/us; pair with --fall-slew. LIVE requires supported Fixed CC setup.")
            sub.add_argument("--fall-slew", help="Falling slew in A/us; pair with --rise-slew. LIVE requires supported Fixed CC setup.")
        elif name == "set-cv":
            sub.add_argument("--voltage", required=True)
            sub.add_argument("--range", required=True, choices=FIXED_RANGE_CHOICES)
        elif name in CR_COMMANDS:
            sub.add_argument("--resistance", required=True, help="Resistance in ohms; applicable range and mode limits apply.")
            sub.add_argument("--range", required=True, choices=FIXED_RANGE_CHOICES)
            if name == "set-cr-led":
                sub.add_argument("--vdrop", required=True, help="LED voltage drop in volts; LIVE CR-LED setup requires Input OFF.")
        elif name == "set-cw":
            sub.add_argument("--power", required=True, help="Power in watts; applicable Fixed CW limits apply.")
        elif name == "set-von":
            sub.add_argument("--voltage", required=True, help="VON threshold in volts; applicable LIVE setup conditions apply.")
            sub.add_argument("--latch", required=True, choices=("on", "off"))
        elif name in TRANSIENT_SETUP_COMMANDS:
            sub.add_argument("--transient-mode", required=True,
                             choices=("continuous", "pulse", "toggle"))
            if name != "set-transient-cw":
                sub.add_argument("--range", required=True, choices=FIXED_RANGE_CHOICES)
            fields = (("level-a", "level-b", "rise-slew", "fall-slew")
                      if name == "set-transient-cc" else ("level-a", "level-b"))
            unit = {"CC": "Amperes", "CV": "Volts", "CR": "Ohms",
                    "CW": "Watts"}[TRANSIENT_SETUP_COMMANDS[name]]
            for field in fields:
                sub.add_argument(f"--{field}", required=True,
                                 help="A/us" if "slew" in field else unit)
            for field in ("width-a", "width-b", "pulse-width"):
                sub.add_argument(f"--{field}", default=argparse.SUPPRESS, help="Seconds")
        elif name == "set-list-cc":
            data = sub.add_mutually_exclusive_group(required=True)
            data.add_argument("--arguments-json", help="Complete LIST configuration JSON.")
            data.add_argument("--file", help="UTF-8 JSON file containing the same LIST configuration.")
        elif name in {"list-save", "list-recall"}:
            sub.add_argument("--slot", required=True, type=int, help="Instrument LIST slot, 1 through 7.")
    return parser
