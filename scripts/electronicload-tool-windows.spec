# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ICON = ROOT / "desktop" / "assets" / "electronicload-icon.ico"
METADATA = [
    *copy_metadata("electronicload-tool", recursive=True),
    *copy_metadata("fastapi", recursive=True),
    *copy_metadata("uvicorn", recursive=True),
    # Preserve the installed PyInstaller COPYING.txt, including its bootloader exception.
    *copy_metadata("pyinstaller"),
]
# Use the license of the actual Python installation supplying the frozen runtime.
PYTHON_LICENSE = next((Path(sys.base_prefix) / name for name in ("LICENSE.txt", "LICENSE")
                       if (Path(sys.base_prefix) / name).is_file()), None)
if PYTHON_LICENSE is None or not PYTHON_LICENSE.stat().st_size:
    raise RuntimeError("Missing Python runtime license in the base installation.")
def package_data(package, subdir):
    # Collect from this spec's own source tree (the formal snapshot when the
    # spec runs there), never through the editable install, which resolves
    # to the original checkout and could add ignored files the snapshot
    # does not contain.
    origin = SRC / package / subdir
    return [(str(path), str(Path(package) / subdir / path.relative_to(origin).parent))
            for path in sorted(origin.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts]


CLI_HELP = package_data("electronicload_tool_cli", "help")
STATIC = package_data("electronicload_tool_webui", "static")
# The product uses System VISA only. @ivi is loaded dynamically by PyVISA;
# do not add pyvisa-py or vendor VISA DLLs to the product.
VISA = ["pyvisa.ctwrapper"]
UVICORN = ["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
           "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
           "uvicorn.lifespan.on"]

def analyze(entry, datas, hidden):
    return Analysis([str(ROOT / "scripts" / "windows_entries" / (entry + ".py"))],
                    pathex=[str(SRC)], datas=datas, hiddenimports=hidden)

cli = analyze("cli", [*METADATA, *CLI_HELP, (str(PYTHON_LICENSE), "licenses/python")], VISA)
launcher = analyze("launcher", [*METADATA, *STATIC,
                                (str(ICON), "electronicload_tool_webui/assets")], VISA + UVICORN)
host = analyze("host", [*METADATA, *STATIC], VISA + UVICORN)

def executable(analysis, name, console, *, product_icon=True):
    options = {"icon": str(ICON)} if product_icon else {}
    return EXE(PYZ(analysis.pure), analysis.scripts, exclude_binaries=True,
               name=name, console=console, contents_directory="_internal", **options)

COLLECT(
    executable(cli, "electronicload-tool", True),
    executable(launcher, "electronicload-tool-webui-launcher", False),
    executable(host, "electronicload-tool-webui-host", True, product_icon=False),
    cli.binaries, cli.datas, launcher.binaries, launcher.datas, host.binaries, host.datas,
    name="electronicload-tool",
)
