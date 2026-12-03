"""Frozen Windows entry point; keep package-relative imports intact."""

from electronicload_tool_webui._desktop_host import main

if __name__ == "__main__":
    raise SystemExit(main())
