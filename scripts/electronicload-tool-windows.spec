# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
# The project .venv is editable. Replace its checkout source path with the
# selected source without putting setuptools' generated .egg-info ahead of
# the locked environment's installed .dist-info. PyInstaller's Analysis and
# isolated hooks both see the selected source; installed metadata stays first.
checkout_src = Path(sys.prefix).resolve().parent / "src"
sys.path[:] = [path for path in sys.path
               if Path(path).resolve() not in (checkout_src, SRC)]
sys.path.append(str(SRC))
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
CLI_HELP = [(str(SRC / "electronicload_tool_cli" / "help"), "electronicload_tool_cli/help")]
STATIC = [(str(SRC / "electronicload_tool_webui" / "static"), "electronicload_tool_webui/static")]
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
