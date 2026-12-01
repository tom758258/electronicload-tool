"""Small Windows desktop integrations used by the local WebUI."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path, PureWindowsPath
import sys
import threading
from uuid import uuid4


class FolderSelectionUnavailable(RuntimeError):
    """Raised when the native folder selection dialog cannot be opened."""


class FolderOpenUnavailable(RuntimeError):
    """Raised when a PC output folder cannot be opened."""


_FOLDER_PICKER_LOCK = threading.Lock()


def _is_windows() -> bool:
    return sys.platform == "win32"


def _ask_directory(title: str) -> str:
    """Show a native picker owned by an invisible, topmost Tk window."""
    import tkinter as tk
    from tkinter import filedialog

    owner = tk.Tk()
    try:
        # A mapped owner (rather than a withdrawn root) makes the native
        # dialog topmost and keeps it above the browser that requested it.
        # The transparent, borderless owner does not appear on the taskbar.
        owner.withdraw()
        owner.overrideredirect(True)
        owner.attributes("-alpha", 0.0)
        owner.attributes("-topmost", True)
        owner.geometry(
            f"1x1+{owner.winfo_screenwidth() // 2}+{owner.winfo_screenheight() // 2}"
        )
        owner.deiconify()
        owner.update()
        owner.lift()
        owner.focus_force()
        return filedialog.askdirectory(parent=owner, title=title, mustexist=True)
    finally:
        owner.destroy()


def select_directory_with_dialog(locale: str = "en") -> Path | None:
    """Select a Windows folder without spawning PowerShell or a console."""
    if not _is_windows():
        raise FolderSelectionUnavailable("folder selection dialog is unavailable")
    if not _FOLDER_PICKER_LOCK.acquire(blocking=False):
        raise FolderSelectionUnavailable("folder selection dialog is already open")
    try:
        try:
            title = "選擇 PC 輸出資料夾" if locale == "zh-TW" else "Select PC output folder"
            selected = _ask_directory(title)
        except Exception as exc:  # pragma: no cover - native GUI/runtime dependent
            raise FolderSelectionUnavailable("folder selection dialog is unavailable") from exc
    finally:
        _FOLDER_PICKER_LOCK.release()
    return Path(selected) if selected else None


def output_directory(value) -> Path:
    if not isinstance(value, str) or len(value) > 32767:
        raise ValueError("PC output folder must be a valid path string.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("PC output folder must contain valid Unicode.") from exc
    if "\x00" in value:
        raise ValueError("PC output folder contains a null character.")
    normalized = value.strip() or "data"
    if _is_windows():
        windows_path = normalized.replace("/", "\\")
        if windows_path.startswith(("\\\\.\\", "\\\\?\\")):
            raise ValueError("Windows device paths are not output folders.")
        path = PureWindowsPath(windows_path)
        parts = path.parts[1:] if path.anchor else path.parts
        # A UNC anchor includes the server and share, not just separators.
        anchor_parts = path.drive[2:].split("\\") if path.drive.startswith("\\\\") else ()
        if windows_path.startswith("\\\\") and (len(anchor_parts) != 2 or not all(anchor_parts)):
            raise ValueError("Invalid PC output folder path.")
        for part in (*anchor_parts, *parts):
            if any(ch in part for ch in '<>:"|?*') or any(ord(ch) < 32 for ch in part):
                raise ValueError("Invalid PC output folder path.")
        if any(PureWindowsPath(part).is_reserved() for part in parts):
            raise ValueError("Invalid PC output folder path.")
    return Path(normalized)


def trace_csv_path(directory, filename) -> Path:
    return csv_path(directory, filename, prefix="trace")


def csv_path(directory, filename, *, prefix) -> Path:
    """Resolve an explicitly chosen root and accept only a single CSV filename."""
    if not isinstance(filename, str) or len(filename) > 200:
        raise ValueError("CSV filename must be a valid filename.")
    if filename == "":
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        filename = f"{prefix}-{stamp}-{uuid4().hex[:8]}.csv"
    if (filename != filename.strip() or filename.endswith(".")
            or any(ch in filename for ch in '<>:"/\\|?*')
            or any(ord(ch) < 32 for ch in filename)
            or PureWindowsPath(filename).is_reserved()
            or not filename.lower().endswith(".csv") or filename.lower() == ".csv"):
        raise ValueError("Use a single valid .csv filename.")
    try:
        filename.encode("utf-8")
        root = output_directory(directory).resolve()
        path = root / filename
        if path.resolve() != path:
            raise ValueError("CSV target must not redirect outside the selected root.")
        if root.exists() and not root.is_dir():
            raise ValueError("PC output path is not a directory.")
    except (OSError, RuntimeError) as exc:
        raise ValueError("Invalid CSV output path.") from exc
    return path


def open_directory_in_shell(folder: Path) -> Path:
    """Create/open only an explicitly requested directory, never a file."""
    opener = getattr(os, "startfile", None)
    if opener is None or not _is_windows():
        raise FolderOpenUnavailable("Folder opening is unavailable on this platform.")
    try:
        path = folder.resolve()
        if path.exists() and not path.is_dir():
            raise ValueError("PC output path is not a directory.")
        path.mkdir(parents=True, exist_ok=True)
        opener(str(path))
    except (OSError, RuntimeError) as exc:
        raise FolderOpenUnavailable("Could not create or open the PC output folder.") from exc
    return path
