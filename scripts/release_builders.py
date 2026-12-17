"""Shared Python builders for the Windows bundle and Electron Desktop.

The PowerShell entry points are thin wrappers around ``release_tool.py``; the
build logic lives here so ordinary builds and formal release acceptance share
exactly one implementation and chain through Python functions, never through
PowerShell.  Builders only call third-party tools (PyInstaller and
npm/Electron Builder) directly.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXES = ('Electronic Load Tool.exe', 'electronicload-tool.exe',
        'electronicload-tool-webui-launcher.exe', 'electronicload-tool-webui-host.exe')
NOTICES = ('LICENSE', 'THIRD_PARTY_NOTICES.txt')
METADATA_DISTRIBUTIONS = ('electronicload_tool', 'pyvisa', 'fastapi', 'uvicorn',
                          'starlette', 'pydantic', 'anyio')
TK_PROBE = ("import tkinter as tk\n"
            "root = tk.Tk()\n"
            "root.withdraw()\n"
            "root.update()\n"
            "print(root.tk.call('info', 'patchlevel'))\n"
            "root.destroy()\n")


def linked(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def require_windows_x64():
    if (sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64')
            or struct.calcsize('P') != 8):
        raise ValueError('Windows x64 is required')


def require_project_python(root=None):
    root = ROOT if root is None else Path(root)
    if Path(sys.prefix).resolve() != (root / '.venv').resolve():
        raise ValueError('Sync the repository .venv with uv before building: '
                         'uv sync --all-extras --locked --link-mode=copy')


def run_command(*args, cwd=None, expected_exit=0, env=None):
    """Default invoke callable; release acceptance passes its logging runner."""
    command = [str(arg) for arg in args]
    print('Run:', subprocess.list2cmdline(command), flush=True)
    try:
        result = subprocess.run(command, cwd=cwd, env=env, check=False,
                                capture_output=True, encoding='utf-8',
                                errors='replace', timeout=1800)
    except subprocess.TimeoutExpired:
        # Never let the raw TimeoutExpired escape: its message carries the
        # full command line into any outer traceback.
        raise RuntimeError('Command timed out after 1800 seconds.') from None
    if result.stdout:
        print(result.stdout, end='', flush=True)
    if result.returncode != expected_exit:
        print(result.stderr, file=sys.stderr)
        raise subprocess.CalledProcessError(result.returncode, command)
    return result.stdout


def require_unlinked_owned(path, owner, *, children=True):
    """Refuse a builder-owned path that a link could redirect outside.

    Every existing component from the target up to the owning root, and
    every existing child, is checked before an external tool (PyInstaller
    --clean, electron-builder, npm) or our own removal can delete through
    a symlinked or junction ancestor or child.  This mirrors the Scopes
    Golden Standard check for retained --clean cleanup.
    """
    path = Path(os.path.abspath(path))
    owner = Path(os.path.abspath(owner))
    if path == owner or owner not in path.parents:
        raise ValueError(f'Build output must stay under its source root: {path}')
    for item in (path, *path.parents):
        if (item.exists() or item.is_symlink()) and linked(item):
            raise ValueError(f'Refusing to use build output through a link: {item}')
        if item == owner:
            break
    if children and path.is_dir():
        for child in path.rglob('*'):
            if linked(child):
                raise ValueError(f'Refusing to use linked build output: {child}')
    return path


def safe_remove_owned(path, owner):
    """Remove a builder-owned output without ever deleting through a link."""
    path = require_unlinked_owned(path, owner)
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def npm_command(*args):
    """Return an argv that runs npm without a shell.

    On Windows ``npm`` is a ``.cmd`` shim, which CreateProcess cannot launch
    directly, so run the bundled npm CLI with Node instead when available.
    """
    npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not npm:
        raise ValueError('npm executable not found')
    if os.name == 'nt' and Path(npm).suffix.lower() in ('.cmd', '.bat'):
        cli = Path(npm).parent / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js'
        node = shutil.which('node')
        if node and cli.is_file():
            return (node, cli, *args)
        return (os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', npm, *args)
    return (npm, *args)


def _tcl_notices(source, bundle, tcl_version):
    # CPython's Windows Tcl data may omit the upstream Tcl distribution
    # notice.  Retain the original if present; otherwise use the verbatim
    # upstream notice checked against Tcl 8.6.12 through 8.6.17.
    # Source: https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms
    tcl_notice = bundle / '_internal' / '_tcl_data' / 'license.terms'
    tk_notice = bundle / '_internal' / '_tk_data' / 'license.terms'
    known = tcl_version in {f'8.6.{patch}' for patch in range(12, 18)}
    upstream = source / 'scripts' / 'licenses' / 'tcl-8.6.license.terms'
    if not tcl_notice.is_file():
        if not known:
            raise ValueError(f'Missing upstream Tcl license for runtime {tcl_version}; '
                             'verify and supply its original notice.')
        tcl_notice.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(upstream, tcl_notice)
    if known:
        # Compare all known-version notices, including ones already present.
        # Accept only line-ending conversion by Git or the distributor.
        expected = upstream.read_bytes().replace(b'\r\n', b'\n')
        actual = tcl_notice.read_bytes().replace(b'\r\n', b'\n')
        if actual != expected:
            raise ValueError('Tcl license notice differs from upstream copy.')
    for notice in (tcl_notice, tk_notice):
        if not notice.is_file() or not notice.stat().st_size:
            raise ValueError(f'Missing Tcl/Tk license notice: {notice}')


def build_bundle(source=None, invoke=None, *, require_windows=True, formal=False):
    """Build the shared PyInstaller onedir bundle from ``source``."""
    source = ROOT if source is None else Path(source)
    invoke = run_command if invoke is None else invoke
    if require_windows:
        require_windows_x64()
    if struct.calcsize('P') != 8:
        raise ValueError('Windows onedir build requires Windows x64 Python.')
    dist_root = source / 'dist'
    bundle = dist_root / 'electronicload-tool'
    work_path = source / 'build' / 'pyinstaller-windows'
    config_dir = source / 'build' / 'pyinstaller-config'
    spec = source / 'scripts' / 'electronicload-tool-windows.spec'
    if not spec.is_file():
        raise ValueError(f'PyInstaller spec not found: {spec}')
    # PyInstaller --noconfirm/--clean replaces its dist/work directories,
    # including the work subdirectory it adds itself, and clears its
    # config/cache directory; validate linked ancestors and existing
    # children before it can delete anything.  The cache is dedicated to
    # this source tree (PYINSTALLER_CONFIG_DIR below) so --clean can
    # never clear the shared per-user PyInstaller cache or race a
    # parallel build using it.
    for owned in (bundle, work_path, config_dir):
        require_unlinked_owned(owned, source)
    # The spec's pathex points Analysis at the snapshot source, so do not
    # put that src on PYTHONPATH: building the wheel/sdist first leaves a
    # *.egg-info there, and copy_metadata would prefer it over the
    # installed dist-info, packaging metadata without a METADATA file.
    # Drop any inherited PYTHONPATH for the same reason; distribution
    # metadata comes from the locked project .venv.
    env = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
    env['PYTHONNOUSERSITE'] = '1'
    env['PYINSTALLER_CONFIG_DIR'] = str(config_dir)
    try:
        invoke(sys.executable, '-m', 'PyInstaller', '--version', cwd=source,
               env=env)
    except subprocess.CalledProcessError as exc:
        raise ValueError('PyInstaller is required; run '
                         'uv sync --all-extras --locked --link-mode=copy.') from exc
    try:
        tcl_version = invoke(sys.executable, '-c', TK_PROBE, cwd=source).strip()
    except subprocess.CalledProcessError as exc:
        raise ValueError('The WebUI Launcher requires a working Tkinter / Tcl/Tk runtime.') from exc
    safe_remove_owned(bundle, source)
    invoke(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
           '--distpath', dist_root, '--workpath', work_path, spec,
           cwd=source, env=env)
    if not bundle.is_dir():
        raise ValueError(f'Windows bundle directory not found: {bundle}')
    for name in NOTICES:
        target = bundle / name
        shutil.copyfile(source / name, target)
        if not target.is_file():
            raise ValueError(f'License notice was not copied into the Windows bundle: {target}')
    _tcl_notices(source, bundle, tcl_version)
    print('Windows onedir bundle built.' if formal
          else f'Windows onedir bundle: {bundle}', flush=True)
    return bundle


def validate_desktop(source, desktop):
    """Port of the former Desktop PowerShell validation, against ``source``."""
    if not desktop.is_dir():
        raise ValueError(f'Electron directory build did not produce: {desktop}')
    for name in (*EXES, 'resources/app.asar'):
        if not (desktop / name).is_file():
            raise ValueError(f'Desktop directory is missing required file: {name}')
    internal = desktop / '_internal'
    internals = [p for p in desktop.rglob('_internal') if p.is_dir()]
    if internals != [internal]:
        raise ValueError('Desktop must share exactly one _internal at the application root.')
    if (desktop / 'resources' / 'backend').exists():
        raise ValueError('Desktop must not contain resources\\backend.')
    libraries = list(desktop.rglob('python*.dll'))
    if not libraries or any(p.parent != internal for p in libraries):
        raise ValueError('Python runtime libraries must exist only in the shared _internal.')
    if any('portable' in p.name.lower() for p in desktop.rglob('*.exe')):
        raise ValueError('Desktop directory build must not produce a portable executable.')
    for relative in ('electronicload_tool_webui/static', 'electronicload_tool_cli/help'):
        origin = source / 'src' / relative
        for asset in sorted(p for p in origin.rglob('*') if p.is_file()):
            target = internal / relative / asset.relative_to(origin)
            if not target.is_file() or digest(asset) != digest(target):
                raise ValueError(f'Missing or different packaged asset: '
                                 f'{relative}/{asset.relative_to(origin).as_posix()}')
        if (desktop / relative).exists():
            raise ValueError(f'Duplicate assets outside _internal: {relative}')
    icon = internal / 'electronicload_tool_webui' / 'assets' / 'electronicload-icon.ico'
    source_icon = source / 'desktop' / 'assets' / 'electronicload-icon.ico'
    if not icon.is_file() or digest(icon) != digest(source_icon):
        raise ValueError('Missing or different Launcher icon.')
    for distribution in METADATA_DISTRIBUTIONS:
        metadata = list(internal.glob(f'{distribution}-*.dist-info'))
        if len(metadata) != 1 or not (metadata[0] / 'METADATA').is_file():
            raise ValueError(f'Missing or duplicate package metadata: {distribution}')


def build_desktop(source=None, invoke=None, *, require_windows=True, bundle_builder=None,
                  formal=False):
    """Build the shared bundle plus the Electron Desktop directory."""
    source = ROOT if source is None else Path(source)
    invoke = run_command if invoke is None else invoke
    if require_windows:
        require_windows_x64()
    desktop_root = source / 'desktop'
    desktop_dist = source / 'dist' / 'desktop'
    desktop = desktop_dist / 'win-unpacked'
    shared_bundle = source / 'dist' / 'electronicload-tool'
    if bundle_builder is None:
        build_bundle(source, invoke, require_windows=require_windows, formal=formal)
    else:
        bundle_builder(source, invoke)
    if not shared_bundle.is_dir():
        raise ValueError(f'Shared Windows bundle not found: {shared_bundle}')
    # electron-builder replaces dist/desktop and npm ci replaces
    # desktop/node_modules; refuse linked ancestors/targets first.
    require_unlinked_owned(desktop_root, source, children=False)
    require_unlinked_owned(desktop_root / 'node_modules', source, children=False)
    safe_remove_owned(desktop_dist, source)
    invoke(*npm_command('ci'), cwd=desktop_root)
    invoke(*npm_command('run', 'check'), cwd=desktop_root)
    invoke(*npm_command('run', 'dist:win'), cwd=desktop_root)
    if not desktop.is_dir():
        raise ValueError(f'Electron directory build did not produce: {desktop}')
    require_unlinked_owned(shared_bundle, source)
    for entry in sorted(shared_bundle.iterdir()):
        if linked(entry):
            raise ValueError(f'Linked build output: {entry}')
        target = desktop / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, dirs_exist_ok=True)
        else:
            shutil.copyfile(entry, target)
    validate_desktop(source, desktop)
    print('Desktop directory validated.' if formal
          else f'Desktop directory validated: {desktop}', flush=True)
    return desktop
