"""Frozen Windows entry point; keep package-relative imports intact."""

import os
import sys

if __name__ == "__main__":
    # PyInstaller windowed processes have no standard console streams.
    # Some Uvicorn/Tk dependencies inspect them during initialization.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    from electronicload_tool_webui.launcher import main
    raise SystemExit(main())
