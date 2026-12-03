# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ICON = ROOT / "desktop" / "assets" / "electronicload-icon.ico"
METADATA = [
    *copy_metadata("electronicload-tool", recursive=True),
    *copy_metadata("fastapi", recursive=True),
    *copy_metadata("uvicorn", recursive=True),
]
CLI_HELP = collect_data_files("electronicload_tool_cli", includes=["help/*"])
STATIC = collect_data_files("electronicload_tool_webui", includes=["static/*", "static/help/*"])
# The product uses System VISA only. @ivi is loaded dynamically by PyVISA;
# do not add pyvisa-py or vendor VISA DLLs to the product.
VISA = ["pyvisa.ctwrapper"]
UVICORN = ["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
           "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
           "uvicorn.lifespan.on"]

def analyze(entry, datas, hidden):
    return Analysis([str(ROOT / "scripts" / "windows_entries" / (entry + ".py"))],
                    pathex=[str(SRC)], datas=datas, hiddenimports=hidden)

cli = analyze("cli", [*METADATA, *CLI_HELP], VISA)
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
