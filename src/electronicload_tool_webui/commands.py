"""Presentation catalog and explicit Core dispatch for implemented workspaces."""

from decimal import Decimal
from pathlib import Path

from electronicload_tool_core import (control, discovery, protection, readback, readonly,
                                      sequence, trace, trigger, workflows)
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID, MODEL_TOKEN
from electronicload_tool_core.visa import (PRODUCT_BACKEND, PRODUCT_TRANSPORTS,
                                          product_serial_options, validate_connection)

from .desktop import csv_path, trace_csv_path

MODES = ("live", "simulate", "dry-run")
OFFLINE_MODES = ("simulate", "dry-run")
# Presentation only. Core owns registered identity and command semantics.
GROUPS = (
    ("system", "System", "系統", (
        ("system-information", "System Information", "系統資訊", "system-information"),
        ("configuration-readback", "Configuration Readback", "設定讀回", "readback"),
        ("scpi-error-queue", "SCPI Error Queue", "SCPI 錯誤佇列", "error"),
    )),
    ("input-fixed", "Input / Fixed", "輸入 / 固定模式", (
        ("input-control", "Input Control", "輸入控制", "input-state"),
        ("fixed-mode", "Fixed Mode", "固定模式", "fixed-status"),
        ("von-setup", "VON Setup", "VON 設定", "von-status"),
        ("short-control", "Short Control", "短路控制", "short-status"),
        ("cr-led-setup", "CR-LED Setup", "CR-LED 設定", "cr-led-status"),
        ("current-slow-rise", "Current Slow Rise", "電流緩升", "current-slow-rise-status"),
        ("input-timer", "Input Timer", "輸入計時器", "input-timer-status"),
    )),
    ("measurement", "Measurement", "量測", (
        ("measurement", "Measurement", "量測", "measure"),
        ("min-max", "Min / Max", "最小 / 最大值", "measure-min-max"),
        ("discharge-measurement", "Discharge Readback", "放電資訊讀取", "measure-discharge"),
        ("average-setup", "Average Setup", "平均設定", "average-status"),
        ("trace-capture", "TRACE Capture", "TRACE 擷取", "trace-status"),
    )),
    ("dynamic-load", "Advanced Load", "進階負載", (
        ("transient-setup", "Transient Setup", "動態模式設定", "transient-status"),
        ("list-editor", "LIST Editor", "LIST 編輯器", "list-status"),
        ("trigger-setup", "Trigger Setup", "觸發設定", "trigger-status"),
    )),
    ("protection", "Protection", "保護", (
        ("protection-setup", "Protection Setup", "保護設定", "protection-status"),
        ("clear-protection", "Clear Protection", "清除保護", "protection-status"),
    )),
    ("workflows", "Workflows", "工作流程", (
        ("sequence-editor", "Sequence Editor", "序列編輯器", "sequence"),
        ("measure-log", "Measure Log", "量測記錄", "measure-log"),
        ("measure-until", "Measure Until", "條件量測", "measure-until"),
        ("timed-load", "Timed Load", "定時負載", "cc-timed-load"),
        ("discharge-test", "Discharge Test", "放電測試", "cc-discharge"),
    )),
)
LONG_COMMANDS = frozenset({sequence.COMMAND, *workflows.COMMANDS})
CANCELLABLE_COMMANDS = LONG_COMMANDS | {"trace-start"}
WORKFLOW_CSV_COMMANDS = frozenset(workflows.COMMANDS)
FIXED_COMMANDS = {"set-cc": "current", "set-cv": "voltage", "set-cr": "resistance", "set-cw": "power"}
SYSTEM_INFORMATION_COMMANDS = ("identify", "scpi-version", "display-mode")
SYSTEM_QUERY_JOBS = frozenset({"system-information", *readonly.SYSTEM_QUERIES})
AUXILIARY_SETUP_FIELDS = {
    "set-von": {"voltage", "latch"},
    "set-cr-led": {"resistance", "range", "vdrop"},
    "set-input-timer": {"seconds"},
    "set-average": {"count"},
}
AUXILIARY_COMMANDS = frozenset({
    *control.AUXILIARY_COMMANDS, *control.INPUT_TIMER_COMMANDS,
    *control.AVERAGE_COMMANDS, *control.SLOW_RISE_COMMANDS,
    "set-cr-led", "cr-led-status",
})
DYNAMIC_SETUP_COMMANDS = frozenset({*control.TRANSIENT_SETUP_COMMANDS, "set-list-cc", "trigger-configure"})
DYNAMIC_COMMANDS = frozenset({*control.TRANSIENT_COMMANDS, *control.LIST_COMMANDS,
                              *control.TRIGGER_COMMANDS})
WORKSPACE_COMMANDS = {
    "trace-capture": ("trace-status", "trace-configure", "trace-start"),
    "protection-setup": ("protection-status", "protection-set"),
    "clear-protection": ("protection-status", "protection-clear"),
    "transient-setup": ("transient-status", *control.TRANSIENT_SETUP_COMMANDS,
                        "transient-enable", "transient-disable", "transient-trigger"),
    "list-editor": ("list-status", "set-list-cc", "list-save", "list-recall", "list-trigger", "list-exit"),
    "trigger-setup": ("trigger-status", "trigger-configure"),
    "system-information": ("system-information", *SYSTEM_INFORMATION_COMMANDS),
    "von-setup": ("von-status", "set-von"),
    "short-control": ("short-status", "short-on", "short-off"),
    "cr-led-setup": ("cr-led-status", "set-cr-led"),
    "current-slow-rise": ("current-slow-rise-status", "current-slow-rise-enable",
                          "current-slow-rise-disable"),
    "input-timer": ("input-timer-status", "set-input-timer",
                    "input-timer-enable", "input-timer-disable"),
    "average-setup": ("average-status", "set-average"),
    "fixed-mode": ("fixed-status", "fixed-slew-status", *FIXED_COMMANDS),
    "input-control": ("input-state", "input-on", "input-off"),
}
COMMANDS = frozenset(
    command for _, _, _, rows in GROUPS for wid, _, _, primary in rows
    for command in WORKSPACE_COMMANDS.get(wid, (primary,)) if command
) | {"list-resources"}
LIVE_COMMANDS = COMMANDS & (
    readonly.PRODUCT_LIVE_COMMANDS | control.PRODUCT_LIVE_COMMANDS
    | set(readback.COMMANDS) | set(trace.TRACE_COMMANDS) | set(protection.COMMANDS)
    | LONG_COMMANDS | {"list-resources"}
)
if set(SYSTEM_INFORMATION_COMMANDS) <= LIVE_COMMANDS:
    LIVE_COMMANDS |= {"system-information"}


def validate_resource(resource):
    if not isinstance(resource, str):
        raise ValueError("An explicit VISA resource is required.")
    validate_connection(resource, "system", required=True,
                        asrl=product_serial_options(resource, "live") is not None)


def available_resources():
    # Passive enumeration only; never probe or select an ASRL device.
    result = discovery.discover_resources(live_only=False)
    resources = []
    for row in result["resources"]:
        try:
            validate_resource(row["resource"])
        except (ValueError, LoadError):
            continue
        resources.append(row)
    return {**result, "count": len(resources), "resources": resources}


def workspace_capabilities(workspace):
    if workspace == "list-editor":
        return {"min_steps": control.LIST_MIN_STEPS, "max_steps": control.LIST_MAX_STEPS,
                "min_slot": control.LIST_MIN_SLOT, "max_slot": control.LIST_MAX_SLOT,
                "infinite_repeat": control.LIST_INFINITE_REPEAT,
                "software_sources": {mode: trigger.software_source_options("list", mode) for mode in MODES}}
    if workspace == "transient-setup":
        return {"software_sources": {mode: trigger.software_source_options("transient", mode) for mode in MODES}}
    if workspace == "protection-setup":
        return {"hardware_power_write_max": str(protection.LIMITS["hardware_power_limit"]),
                "hardware_power_readback_max": str(protection.HARDWARE_POWER_READBACK_MAX)}
    if workspace in {"timed-load", "discharge-test"}:
        command = "cc-timed-load" if workspace == "timed-load" else "cc-discharge"
        return {"live_settings": {key: str(value) for key, value in workflows.product_cc_settings(command).items()},
                "live_confirmation": {key: str(value) for key, value in workflows.product_cc_confirmation().items()}}
    return {}


def supported_devices():
    return [{**model, "backend": PRODUCT_BACKEND, "webui_live": bool(LIVE_COMMANDS),
             "transports": list(PRODUCT_TRANSPORTS), "offline_modes": list(OFFLINE_MODES)}
            for model in models()]


def context_commands(context):
    mode = context["mode"]
    if mode == "live":
        return LIVE_COMMANDS if context["resource"] else {"list-resources"}
    return COMMANDS - {"list-resources"}


def catalog() -> list[dict]:
    return [
        {"id": group_id, "label": en, "label_zh": zh, "workspaces": [
            {"id": wid, "label": title, "label_zh": localized, "command": command,
             "commands": list(WORKSPACE_COMMANDS.get(wid, (command,))) if command else [],
             "modes": list(MODES) if command in LIVE_COMMANDS else list(OFFLINE_MODES) if command else [],
             "implemented": command is not None, "capabilities": workspace_capabilities(wid)}
            for wid, title, localized, command in rows
        ]}
        for group_id, en, zh, rows in GROUPS
    ]


def models() -> list[dict]:
    return [{"model_id": MODEL_ID, "canonical_model": MODEL_TOKEN}]


def finite_number(value):
    if type(value) not in (int, Decimal) or (isinstance(value, Decimal) and not value.is_finite()):
        raise ValueError("Expected a finite JSON number.")


def dynamic_arguments(command, parameters):
    """Strict JSON types; Core owns complete settings and domain validation."""
    if command in control.TRANSIENT_SETUP_COMMANDS:
        for key, value in parameters.items():
            if key in {"range", "transient_mode"}:
                if not isinstance(value, str):
                    raise ValueError("Expected a setting token.")
            else:
                finite_number(value)
        return {"transient": parameters}
    if command == "set-list-cc":
        if (parameters.keys() != control.LIST_FIELDS or not isinstance(parameters["range"], str)
                or type(parameters["repeat_count"]) is not int or not isinstance(parameters["steps"], list)):
            raise ValueError("LIST requires range, integer repeat_count and steps.")
        for step in parameters["steps"]:
            if not isinstance(step, dict) or step.keys() != {"current_a", "slew_a_per_us", "width_s"}:
                raise ValueError("Each LIST step requires current, slew and width.")
            for value in step.values():
                finite_number(value)
        return {"list_configuration": parameters}
    if command in {"list-save", "list-recall"}:
        if parameters.keys() != {"slot"} or type(parameters["slot"]) is not int:
            raise ValueError("Expected an integer slot.")
        return {"slot": parameters["slot"]}
    if command == "trigger-configure":
        source = parameters.get("source")
        if not isinstance(source, str) or parameters.keys() != (
                {"source", "interval_s"} if source == "TIMER" else {"source"}):
            raise ValueError("Expected Source and applicable TIMER interval.")
        if "interval_s" in parameters:
            finite_number(parameters["interval_s"])
        return {"trigger_source": source, "trigger_interval": parameters.get("interval_s")}
    if parameters:
        raise ValueError("This command requires an empty parameters object.")
    return {}


def trace_configuration_preview(parameters):
    if not isinstance(parameters, dict) or parameters.keys() != trace.CONFIG_FIELDS:
        raise ValueError("Expected TRACE source, points and interval_s.")
    finite_number(parameters["interval_s"])
    configuration, duration = trace.validate_configuration(**parameters)
    return {"sample_count": configuration["sample_count"], "estimated_duration_s": duration}


def trace_arguments(command, parameters):
    if command == "trace-configure":
        trace_configuration_preview(parameters)
        return parameters
    if command == "trace-status":
        if parameters:
            raise ValueError("TRACE status requires empty parameters.")
        return {}
    if not parameters:
        return {}
    if parameters.keys() != {"csv_output"}:
        raise ValueError("TRACE start accepts only csv_output.")
    output = parameters["csv_output"]
    if not isinstance(output, dict) or output.keys() != {
        "pc_output_dir", "filename", "format", "time_columns"
    }:
        raise ValueError("Invalid TRACE CSV options.")
    path = trace_csv_path(output["pc_output_dir"], output["filename"])
    args = {"csv": str(path), "csv_format": output["format"],
            "csv_time_columns": output["time_columns"]}
    trace.validate_csv(args)
    return args


def long_arguments(command, parameters, *, mode):
    """Prepare only the supported adapter fields; leave domain policy in Core."""
    if not isinstance(parameters, dict):
        raise ValueError("Parameters must be an object.")
    if command == sequence.COMMAND:
        if "document" not in parameters or parameters.keys() - {"document", "confirm_input_on"}:
            raise ValueError("Sequence requires a document and optional run confirmation.")
        document = parameters["document"]
        _, steps, contains_on = sequence.validate_document(document)
        confirmed = parameters.get("confirm_input_on", False)
        if type(confirmed) is not bool:
            raise ValueError("Run confirmation must be a boolean.")
        if mode == "live":
            sequence.validate_product_steps(steps)
        if mode != "dry-run" and contains_on and not confirmed:
            raise LoadError("confirmation_required", "Sequence Input ON requires explicit run confirmation.")
        return {"document": document, "confirmed": confirmed}
    args = dict(parameters)
    if "csv" in args:
        raise ValueError("Use the WebUI CSV output options, not an arbitrary path.")
    if "csv_output" in args:
        output = args.pop("csv_output")
        if (command not in WORKFLOW_CSV_COMMANDS or not isinstance(output, dict)
                or output.keys() != {"pc_output_dir", "filename"}):
            raise ValueError("Invalid Workflow CSV options.")
        args["csv"] = str(csv_path(output["pc_output_dir"], output["filename"], prefix=command))
    workflows.validate_product_arguments(command, args, mode=mode)
    return {"arguments": args}


def pre_execution_csv_failure(error):
    """Only explicit evidence of a Workflow CSV failure before execution is safe."""
    error = error or {}
    return (error.get("code") in {"workflow_csv_exists", "workflow_csv_failed", "workflow_csv_path_changed"}
            and (error.get("details") or {}).get("workflow_execution_started") is False)


def sequence_preview(parameters, model_id):
    args = long_arguments(sequence.COMMAND, parameters, mode="dry-run")
    plan = sequence.execute(mode="dry-run", model_id=model_id, **args)
    _, steps, _ = sequence.validate_document(args["document"])
    try:
        sequence.validate_product_steps(steps)
    except LoadError:
        plan["live_eligible"] = False
    else:
        plan["live_eligible"] = True
    return plan


def control_arguments(command, parameters):
    """Validate the adapter schema; Core alone validates numeric domain limits."""
    if not isinstance(parameters, dict):
        raise ValueError("Parameters must be an object.")
    if command in trace.TRACE_COMMANDS:
        return {"arguments": trace_arguments(command, parameters)}
    if command in protection.COMMANDS:
        protection.validate_arguments(command, parameters, json_numbers=True)
        return {"arguments": parameters}
    if command in DYNAMIC_COMMANDS:
        return dynamic_arguments(command, parameters)
    if command in FIXED_COMMANDS:
        field = FIXED_COMMANDS[command]
        required = {field} if command == "set-cw" else {field, "range"}
        optional = {"rise_slew", "fall_slew"} if command == "set-cc" else set()
        if not required <= parameters.keys() or parameters.keys() - required - optional:
            raise ValueError("Missing, unknown or inapplicable Fixed Mode parameters.")
        if bool("rise_slew" in parameters) != bool("fall_slew" in parameters):
            raise ValueError("Supply both slew rates or neither.")
        args = {}
        for name, value in parameters.items():
            if name == "range":
                if not isinstance(value, str) or value not in control.FIXED_RANGE_CHOICES:
                    raise ValueError("Invalid range.")
                args["range_name"] = value
            else:
                if type(value) not in (int, Decimal) or (
                    isinstance(value, Decimal) and not value.is_finite()
                ):
                    raise ValueError("Fixed values must be finite JSON numbers.")
                args[name] = value
        return args
    if command in AUXILIARY_SETUP_FIELDS:
        if parameters.keys() != AUXILIARY_SETUP_FIELDS[command]:
            raise ValueError("Missing, unknown or inapplicable setup parameters.")
        args = {}
        for name, value in parameters.items():
            if name == "range":
                if not isinstance(value, str) or value not in control.FIXED_RANGE_CHOICES:
                    raise ValueError("Invalid range.")
                args["range_name"] = value
            elif name == "latch":
                if value not in ("on", "off"):
                    raise ValueError("Latch must be on or off.")
                args[name] = value
            elif name in ("seconds", "count"):
                if type(value) is not int:
                    raise ValueError("Expected a JSON integer.")
                args[name] = value
            else:
                if type(value) not in (int, Decimal) or (
                    isinstance(value, Decimal) and not value.is_finite()
                ):
                    raise ValueError("Setup values must be finite JSON numbers.")
                args[name] = value
        return args
    if command == "error":
        if parameters.keys() - {"all"}:
            raise ValueError("Unknown Error Queue parameters.")
        all_errors = parameters.get("all", False)
        readonly.validate_error_queue_all(all_errors)
        return {"all_errors": all_errors}
    if command in readonly.NATIVE_MEASUREMENTS:
        if parameters.keys() - {"metric"} or (
            "metric" in parameters and not isinstance(parameters["metric"], str)
        ):
            raise ValueError("Expected an applicable measurement metric.")
        metric = parameters.get("metric")
        readonly.validate_metric(command, metric)
        return {"metric": metric}
    if command == "input-on":
        if parameters != {"confirmed": True} or parameters.get("confirmed") is not True:
            raise ValueError("Input ON requires explicit confirmation.")
        return {"confirmed": True}
    if parameters:
        raise ValueError("This command requires an empty parameters object.")
    return {}


def validate_parameters(command, parameters, model_id, *, mode="dry-run"):
    if command in LONG_COMMANDS:
        return long_arguments(command, parameters, mode=mode)
    args = control_arguments(command, parameters)
    if (command in FIXED_COMMANDS or command in AUXILIARY_SETUP_FIELDS
            or command in DYNAMIC_SETUP_COMMANDS or command in {"list-save", "list-recall"}):
        # A Core dry-run validates exact values without reading/mutating the simulator.
        control.execute(command, mode="dry-run", model_id=model_id, **args)
    return args


def _system_information(common, system_query_simulator):
    """One foreground job, three existing Core reads, no synthetic device data."""
    result = {}
    plans = {}
    for command in SYSTEM_INFORMATION_COMMANDS:
        arguments = dict(common)
        if command in readonly.SYSTEM_QUERIES and common["mode"] == "simulate":
            arguments["simulator"] = system_query_simulator
        try:
            observed = readonly.execute(command, **arguments)
        except LoadError as exc:
            exc.details.update(partial=result, failed_command=command)
            raise
        if common["mode"] == "dry-run":
            plans[command] = observed
        elif command == "identify":
            result.update(observed)
        else:
            field = {"scpi-version": "scpi_version", "display-mode": "display_mode"}[command]
            result[field] = observed[field]
    return {"hardware_access": False, "plans": plans} if common["mode"] == "dry-run" else result


def _verify_csv_target(filename, *, workflow):
    """Recheck the admitted path without treating filesystem failure as instrument I/O."""
    path = Path(filename)
    code = "workflow_csv_path_changed" if workflow else "trace_csv_path_changed"
    details = {"workflow_execution_started": False} if workflow else {}
    try:
        changed = path.resolve() != path
    except (OSError, RuntimeError) as exc:
        raise LoadError(code, "Could not verify CSV output path before execution.", 3, **details) from exc
    if changed:
        raise LoadError(code, "CSV output path changed before execution.", **details)


def execute(command: str, context: dict, simulator, parameters=None, *,
            system_query_simulator=None, trace_args=None, cancel=None, long_args=None,
            execution_evidence=None, on_sample=None) -> dict:
    """Call Core directly with the immutable admitted context."""
    mode = context["mode"]
    if command not in COMMANDS or mode not in MODES or (
            mode == "live" and command not in LIVE_COMMANDS
            or mode != "live" and command == "list-resources"):
        raise ValueError("Command is not available in this WebUI execution mode.")
    if command in LONG_COMMANDS:
        args = long_args if long_args is not None else long_arguments(
            command, {} if parameters is None else parameters, mode=mode)
    else:
        args = (trace_args if command == "trace-start" and trace_args is not None
                else control_arguments(command, {} if parameters is None else parameters))
    if command == "list-resources":
        return available_resources()
    if mode == "live":
        validate_resource(context.get("resource"))
    common = {"mode": mode, "model_id": (context["expected_model_id"] if mode == "live"
                                         else context["planning_model_id"]),
              "resource": context.get("resource") if mode == "live" else None,
              "backend": "system",
              "simulator": simulator if mode == "simulate" else None}
    if command in LONG_COMMANDS:
        if command == sequence.COMMAND:
            return sequence.execute(**common, **args, stop=cancel, execution_evidence=execution_evidence)
        if args["arguments"].get("csv"):
            _verify_csv_target(args["arguments"]["csv"], workflow=True)
        return workflows.execute(command, **common, **args, stop=cancel, execution_evidence=execution_evidence,
                                 **({"on_sample": on_sample} if on_sample is not None else {}))
    if command in trace.TRACE_COMMANDS:
        if command == "trace-start" and args["arguments"].get("csv"):
            _verify_csv_target(args["arguments"]["csv"], workflow=False)
        return trace.execute(command, **common, **args, cancel=cancel)
    if command in protection.COMMANDS:
        return protection.execute(command, **common, **args)
    if command == "system-information":
        return _system_information(common, system_query_simulator)
    if command in {"transient-status", "list-status"}:
        return readback.execute(command, **common)
    if (command in FIXED_COMMANDS or command in AUXILIARY_COMMANDS or command in DYNAMIC_COMMANDS
            or command in ("input-on", "input-off")):
        return control.execute(command, **common, **args)
    if command in readonly.SYSTEM_QUERIES and mode == "simulate":
        common["simulator"] = system_query_simulator
    if command == "readback":
        return readback.execute(command, **common)
    if command in ("fixed-status", "fixed-slew-status"):
        result = readback.execute(command, **common)
        if command == "fixed-status" and context["mode"] == "dry-run":
            return {**result, "conditional_read": "fixed-slew-status (Fixed CC only)"}
        if command == "fixed-status" and result.get("function") == "CC":
            try:
                slew = readback.execute("fixed-slew-status", **common)
            except LoadError as exc:
                exc.details["partial"] = result
                raise
            result = {**result, **slew}
        return result
    return readonly.execute(command, **common, **args)
