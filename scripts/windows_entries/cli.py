"""Frozen Windows entry point; keep package-relative imports intact."""

from electronicload_tool_cli.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
