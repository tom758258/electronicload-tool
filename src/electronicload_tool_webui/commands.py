"""Presentation catalog and explicit offline Core dispatch."""

from decimal import Decimal

from electronicload_tool_core import control, readback, readonly
from electronicload_tool_core.errors import LoadError
from electronicload_tool_core.identity import MODEL_ID, MODEL_TOKEN

MODES = ("live", "simulate", "dry-run")
OFFLINE_MODES = ("simulate", "dry-run")
# Presentation only. Core owns registered identity and command semantics.
GROUPS = (
    ("system", "System", "系統", (
        ("system-information", "System Information", "系統資訊", "identify"),
        ("configuration-readback", "Configuration Readback", "設定讀回", None),
        ("scpi-error-queue", "SCPI Error Queue", "SCPI 錯誤佇列", None),
    )),
    ("input-fixed", "Input / Fixed", "輸入 / 固定模式", (
        ("input-control", "Input Control", "輸入控制", "input-state"),
        ("fixed-mode", "Fixed Mode", "固定模式", "fixed-status"),
        ("von-setup", "VON Setup", "VON 設定", None),
        ("short-control", "Short Control", "短路控制", None),
        ("cr-led-setup", "CR-LED Setup", "CR-LED 設定", None),
        ("current-slow-rise", "Current Slow Rise", "電流緩升", None),
        ("input-timer", "Input Timer", "輸入計時器", None),
    )),
    ("measurement", "Measurement", "量測", (
        ("measurement", "Measurement", "量測", "measure"),
        ("min-max", "Min / Max", "最小 / 最大值", None),
        ("discharge-measurement", "Discharge Measurement", "放電量測", None),
        ("average-setup", "Average Setup", "平均設定", None),
        ("trace-capture", "TRACE Capture", "TRACE 擷取", None),
    )),
    ("transient", "Transient", "動態模式", (
        ("transient-setup", "Transient Setup", "動態模式設定", None),
    )),
    ("list", "LIST", "LIST", (("list-editor", "LIST Editor", "LIST 編輯器", None),)),
    ("trigger", "Trigger", "觸發", (("trigger-setup", "Trigger Setup", "觸發設定", None),)),
    ("protection", "Protection", "保護", (
        ("protection-setup", "Protection Setup", "保護設定", None),
    )),
    ("sequence", "Sequence", "序列", (
        ("sequence-editor", "Sequence Editor", "序列編輯器", None),
    )),
    ("workflows", "Workflows", "工作流程", (
        ("measure-log", "Measure Log", "量測記錄", None),
        ("measure-until", "Measure Until", "條件量測", None),
        ("timed-load", "Timed Load", "定時負載", None),
        ("discharge-test", "Discharge Test", "放電測試", None),
    )),
)
FIXED_COMMANDS = {"set-cc": "current", "set-cv": "voltage", "set-cr": "resistance", "set-cw": "power"}
WORKSPACE_COMMANDS = {
    "fixed-mode": ("fixed-status", "fixed-slew-status", *FIXED_COMMANDS),
    "input-control": ("input-state", "input-on", "input-off"),
}
COMMANDS = frozenset(
    command for _, _, _, rows in GROUPS for wid, _, _, primary in rows
    for command in WORKSPACE_COMMANDS.get(wid, (primary,)) if command
)


def catalog() -> list[dict]:
    return [
        {"id": group_id, "label": en, "label_zh": zh, "workspaces": [
            {"id": wid, "label": title, "label_zh": localized, "command": command,
             "commands": list(WORKSPACE_COMMANDS.get(wid, (command,))) if command else [],
             "modes": list(OFFLINE_MODES) if command else [],
             "implemented": command is not None}
            for wid, title, localized, command in rows
        ]}
        for group_id, en, zh, rows in GROUPS
    ]


def models() -> list[dict]:
    return [{"model_id": MODEL_ID, "canonical_model": MODEL_TOKEN}]


def control_arguments(command, parameters):
    """Validate the adapter schema; Core alone validates numeric domain limits."""
    if not isinstance(parameters, dict):
        raise ValueError("Parameters must be an object.")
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
    if command == "input-on":
        if parameters != {"confirmed": True} or parameters.get("confirmed") is not True:
            raise ValueError("Input ON requires explicit confirmation.")
        return {"confirmed": True}
    if parameters:
        raise ValueError("This command requires an empty parameters object.")
    return {}


def validate_parameters(command, parameters, model_id):
    args = control_arguments(command, parameters)
    if command in FIXED_COMMANDS:
        # A Core dry-run validates exact values without reading/mutating the simulator.
        control.execute(command, mode="dry-run", model_id=model_id, **args)


def execute(command: str, context: dict, simulator, parameters=None) -> dict:
    """Call Core directly; never admit hardware or contributor execution."""
    if command not in COMMANDS or context["mode"] not in OFFLINE_MODES:
        raise ValueError("Command is not available in this WebUI execution mode.")
    args = control_arguments(command, {} if parameters is None else parameters)
    common = {"mode": context["mode"], "model_id": context["planning_model_id"],
              "backend": "system",
              "simulator": simulator if context["mode"] == "simulate" else None}
    if command in FIXED_COMMANDS or command in ("input-on", "input-off"):
        return control.execute(command, **common, **args)
    if command in ("fixed-status", "fixed-slew-status"):
        result = readback.execute(command, resource=None, **common)
        if command == "fixed-status" and context["mode"] == "dry-run":
            return {**result, "conditional_read": "fixed-slew-status (Fixed CC only)"}
        if command == "fixed-status" and result.get("function") == "CC":
            try:
                slew = readback.execute("fixed-slew-status", resource=None, **common)
            except LoadError as exc:
                exc.details["partial"] = result
                raise
            result = {**result, **slew}
        return result
    return readonly.execute(command, **common)
