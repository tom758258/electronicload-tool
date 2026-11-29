"""Presentation catalog and explicit offline Core dispatch."""

from electronicload_tool_core.identity import MODEL_ID, MODEL_TOKEN
from electronicload_tool_core import readonly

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
        ("fixed-mode", "Fixed Mode", "固定模式", None),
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
COMMANDS = frozenset(row[3] for _, _, _, rows in GROUPS for row in rows if row[3])


def catalog() -> list[dict]:
    return [
        {"id": group_id, "label": en, "label_zh": zh, "workspaces": [
            {"id": wid, "label": title, "label_zh": localized, "command": command,
             "modes": list(OFFLINE_MODES) if command else [],
             "implemented": command is not None}
            for wid, title, localized, command in rows
        ]}
        for group_id, en, zh, rows in GROUPS
    ]


def models() -> list[dict]:
    return [{"model_id": MODEL_ID, "canonical_model": MODEL_TOKEN}]


def execute(command: str, context: dict, simulator) -> dict:
    """Call Core directly; never admit hardware or contributor execution."""
    if command not in COMMANDS or context["mode"] not in OFFLINE_MODES:
        raise ValueError("Command is not available in this WebUI execution mode.")
    return readonly.execute(
        command, mode=context["mode"], model_id=context["planning_model_id"],
        backend="system", simulator=simulator if context["mode"] == "simulate" else None,
    )
