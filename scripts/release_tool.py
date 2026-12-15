"""Maintainer-only Windows release build, artifact validation and offline acceptance."""
from __future__ import annotations

import argparse
import configparser
from email.parser import BytesParser
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import time
import traceback
import uuid
import zipfile

if __package__:
    from .release_test_evidence import CiFailure, child_env, select_evidence, valid_evidence
else:
    from release_test_evidence import CiFailure, child_env, select_evidence, valid_evidence

ROOT = Path(__file__).resolve().parents[1]
TOOL = 'electronicload-tool'
DIST = 'electronicload_tool'
STEPS = ('git-source', 'required-tools', 'versions', 'tests', 'build-release', 'release-layout',
         'wheel-install', 'sdist-install', 'preflight', 'source-unchanged')
EXES = {'Electronic Load Tool.exe', 'electronicload-tool.exe',
        'electronicload-tool-webui-launcher.exe', 'electronicload-tool-webui-host.exe'}


def version_of(root=None):
    root = ROOT if root is None else root
    value = project_metadata(root).get('version')
    if not isinstance(value, str) or not re.fullmatch(r'[0-9][A-Za-z0-9.!+_-]*', value):
        raise ValueError('Invalid project version')
    desktop = json.loads((root / 'desktop/package.json').read_text(encoding='utf-8'))
    lock = json.loads((root / 'desktop/package-lock.json').read_text(encoding='utf-8'))
    if any(v != value for v in (desktop['version'], lock['version'], lock['packages']['']['version'])):
        raise ValueError('Python and Electron package/lock versions must match')
    return value


def names(version):
    return (f'{TOOL}-{version}-windows-x64.zip', f'{DIST}-{version}-py3-none-any.whl',
            f'{DIST}-{version}.tar.gz')


def linked(path):
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return (path.is_symlink() or bool(getattr(info, 'st_file_attributes', 0) & 0x400)
            or getattr(info, 'st_reparse_tag', 0) == getattr(stat, 'IO_REPARSE_TAG_MOUNT_POINT', -1))


def safe_output(path, bases):
    path = Path(os.path.abspath(ROOT / path))
    if not any(path == base or base in path.parents for base in bases):
        raise ValueError('Output must remain inside allowed directories')
    if any(linked(item) for item in (path, *path.parents)):
        raise ValueError('Output cannot traverse links')
    resolved = path.resolve()
    if not any(resolved == base.resolve() or base.resolve() in resolved.parents for base in bases):
        raise ValueError('Resolved output escapes allowed directories')
    return path


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check_files(directory, version, *, accepted_hashes=None):
    if any(linked(p) for p in (directory, *directory.parents)) or not directory.is_dir():
        raise ValueError('Expected a regular release directory')
    payloads = set(names(version))
    entries = list(directory.iterdir())
    if {p.name for p in entries} != payloads | {'checksums.txt'} or any(
            not p.is_file() or linked(p) or not p.stat().st_size for p in entries):
        raise ValueError('Release must contain exactly four non-empty regular files')
    hashes = {}
    for line in (directory / 'checksums.txt').read_text(encoding='utf-8').splitlines():
        match = re.fullmatch(r'([0-9a-fA-F]{64})  (.+)', line)
        if not match or match[2] in hashes:
            raise ValueError('Invalid or duplicate checksum entry')
        hashes[match[2]] = match[1].lower()
    if set(hashes) != payloads:
        raise ValueError('Checksum entries must cover exactly the three distributables')
    for name, expected in hashes.items():
        if digest(directory / name) != expected:
            raise ValueError(f'SHA-256 mismatch: {name}')
    if accepted_hashes is not None:
        actual = {**hashes, 'checksums.txt': digest(directory / 'checksums.txt')}
        if actual != accepted_hashes:
            raise ValueError('Release artifacts changed after acceptance')
    return hashes


def original_hashes(directory, version):
    return {**check_files(directory, version), 'checksums.txt': digest(directory / 'checksums.txt')}


def check_metadata(data, version):
    metadata = BytesParser().parsebytes(data)
    if metadata['Name'] != TOOL or metadata['Version'] != version:
        raise ValueError('Distribution identity or version mismatch')


def project_metadata(root=None):
    try:
        import tomllib
    except ImportError:  # Python 3.10: build already depends on tomli.
        import tomli as tomllib
    return tomllib.loads(((root or ROOT) / 'pyproject.toml').read_text(encoding='utf-8'))['project']


def check_package_metadata(data, version):
    from packaging.markers import Marker
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    check_metadata(data, version)
    project = project_metadata()
    metadata = BytesParser().parsebytes(data)
    if (metadata['Name'] != project['name'] or metadata['Requires-Python'] != project['requires-python']
            or metadata['License-Expression'] != project['license']
            or not set(project['license-files']).issubset(metadata.get_all('License-File', []))):
        raise ValueError('Unexpected Python requirement or license metadata')
    extras = project.get('optional-dependencies', {})
    requirements = {Requirement(raw) for raw in project.get('dependencies', [])}
    for extra, dependencies in extras.items():
        for raw in dependencies:
            requirement = Requirement(raw)
            marker = f'extra == "{canonicalize_name(extra)}"'
            if requirement.marker:
                marker = f'({requirement.marker}) and {marker}'
            requirement.marker = Marker(marker)
            requirements.add(requirement)
    if {Requirement(raw) for raw in metadata.get_all('Requires-Dist', [])} != requirements:
        raise ValueError('Distribution dependency metadata mismatch')
    if {canonicalize_name(extra) for extra in metadata.get_all('Provides-Extra', [])} != {
            canonicalize_name(extra) for extra in extras}:
        raise ValueError('Unexpected optional dependency groups')


def check_distributions(directory, version):
    _, wheel, sdist = names(version)
    with zipfile.ZipFile(directory / wheel) as archive:
        metadata = f'{DIST}-{version}.dist-info/METADATA'
        if [n for n in archive.namelist() if n.endswith('.dist-info/METADATA')] != [metadata]:
            raise ValueError('Unexpected wheel metadata layout')
        check_package_metadata(archive.read(metadata), version)
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
            if archive.read(f'{DIST}-{version}.dist-info/licenses/{name}') != (ROOT / name).read_bytes():
                raise ValueError(f'Missing or different wheel license: {name}')
        config = configparser.ConfigParser()
        config.read_string(archive.read(f'{DIST}-{version}.dist-info/entry_points.txt').decode('utf-8'))
        expected = project_metadata()['scripts']
        if dict(config['console_scripts']) != expected:
            raise ValueError('Unexpected wheel console entry points')
        for package in (f'{DIST}_core', f'{DIST}_cli', f'{DIST}_webui'):
            if f'{package}/__init__.py' not in archive.namelist():
                raise ValueError(f'Missing wheel package: {package}')
    with tarfile.open(directory / sdist) as archive:
        root = f'{DIST}-{version}'
        if {n.split('/')[0] for n in archive.getnames()} != {root}:
            raise ValueError('Unexpected sdist root')
        with archive.extractfile(f'{root}/PKG-INFO') as stream:
            check_package_metadata(stream.read(), version)
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
            with archive.extractfile(f'{root}/{name}') as stream:
                if stream.read() != (ROOT / name).read_bytes():
                    raise ValueError(f'Missing or different sdist license: {name}')


def file_manifest(directory):
    if linked(directory) or not directory.is_dir():
        raise ValueError('Expected a regular build directory')
    result = {}
    for path in directory.rglob('*'):
        if linked(path):
            raise ValueError(f'Unexpected link: {path}')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = digest(path)
    return result


def extract_zip(archive_path, destination, root_name):
    if destination.exists() or linked(destination):
        raise ValueError('Extraction directory must be fresh')
    with zipfile.ZipFile(archive_path) as archive:
        seen = set()
        paths = {}
        members = []
        for member in archive.infolist():
            name = member.orig_filename.removesuffix('/')
            parts = name.split('/')
            if (member.orig_filename != member.filename or parts[0] != root_name
                    or (len(parts) == 1 and not member.is_dir())
                    or any(not p or p in ('.', '..') or p.endswith((' ', '.'))
                           or re.search(r'[<>:"\\|?*\x00-\x1f]', p)
                           or (ntpath.isreserved(p) if hasattr(ntpath, 'isreserved')
                               else PureWindowsPath(p).is_reserved()) for p in parts)
                    or name.casefold() in seen
                    or stat.S_IFMT(member.external_attr >> 16) not in
                    (0, stat.S_IFDIR if member.is_dir() else stat.S_IFREG)):
                raise ValueError(f'Invalid ZIP member: {member.filename}')
            seen.add(name.casefold())
            for count in range(1, len(parts) + 1):
                prefix = '/'.join(parts[:count])
                value = (prefix, count < len(parts) or member.is_dir())
                if paths.setdefault(prefix.casefold(), value) != value:
                    raise ValueError('Conflicting ZIP member paths')
            members.append((member, parts))
        destination.mkdir(parents=True)
        for member, parts in members:
            target = destination.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
    target = destination / root_name
    if list(destination.iterdir()) != [target] or not target.is_dir():
        raise ValueError('ZIP must have exactly one application directory')
    return target


ASSET_DIRS = (f'{DIST}_cli/help', f'{DIST}_webui/static')
LAUNCHER_ICON = f'{DIST}_webui/assets/electronicload-icon.ico'
RUNTIME_DISTRIBUTIONS = (DIST, 'pyvisa', 'fastapi', 'uvicorn', 'starlette', 'pydantic', 'anyio')


class ArtifactError(ValueError):
    """A public artifact-contract diagnostic, containing no local absolute paths."""


def check_runtime_assets(target, source):
    internal = target / '_internal'
    for owner in ASSET_DIRS:
        expected = file_manifest(source / 'src' / owner)
        path = internal / owner
        if not path.is_dir() or linked(path):
            raise ArtifactError(f'Missing packaged assets: {owner}')
        actual = file_manifest(path)
        if not expected:
            raise ArtifactError(f'Empty source assets: {owner}')
        if expected != actual:
            missing = sorted(expected.keys() - actual.keys())
            extra = sorted(actual.keys() - expected.keys())
            changed = sorted(k for k in expected.keys() & actual.keys() if expected[k] != actual[k])
            reason, entries = next((reason, entries) for reason, entries in (
                ('missing', missing), ('unexpected', extra), ('SHA-256 mismatch', changed)) if entries)
            raise ArtifactError(f'Invalid packaged assets: {owner}/{entries[0]} ({reason})')
        if (target / owner).exists() or linked(target / owner):
            raise ArtifactError(f'Duplicate packaged assets: {owner}')
    icon = internal / LAUNCHER_ICON
    original = source / 'desktop/assets/electronicload-icon.ico'
    if (not icon.is_file() or linked(icon) or not original.is_file()
            or digest(icon) != digest(original)):
        raise ArtifactError('Missing or different Launcher icon')


def stage_runtime_assets(source, bundle):
    internal = bundle / '_internal'
    if not internal.is_dir() or linked(internal):
        raise ArtifactError('Missing shared bundle runtime')
    # This is the only explicit product-resource staging step. Use exact bytes
    # from the selected source rather than PyInstaller's package-data discovery.
    for owner in ASSET_DIRS:
        origin = source / 'src' / owner
        if not file_manifest(origin):
            raise ArtifactError(f'Empty source assets: {owner}')
        target = safe_output(internal / owner, (internal,))
        if target.exists():
            file_manifest(target)  # Do not follow links in an existing tree.
        shutil.copytree(origin, target, dirs_exist_ok=True)
    icon = safe_output(internal / LAUNCHER_ICON, (internal,))
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / 'desktop/assets/electronicload-icon.ico', icon)
    check_runtime_assets(bundle, source)


def check_layout(target, version, source=None):
    source = ROOT if source is None else source
    internal = target / '_internal'
    if {p.name for p in target.glob('*.exe')} != EXES:
        raise ArtifactError('Desktop root must contain exactly four application EXEs')
    if list(target.rglob('_internal')) != [internal] or not internal.is_dir():
        raise ArtifactError('Expected one shared _internal directory')
    libraries = list(target.rglob('python*.dll'))
    if (not libraries or any(p.parent != internal for p in libraries)
            or (target / 'resources/backend').exists()
            or any('portable' in p.name.lower() for p in target.rglob('*.exe'))):
        raise ArtifactError('Unexpected runtime layout')
    for relative in ('LICENSE', 'THIRD_PARTY_NOTICES.txt', 'LICENSE.electron.txt',
                     'LICENSES.chromium.html', 'resources/app.asar'):
        if not (target / relative).is_file():
            raise ArtifactError(f'Missing {relative}')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        if (target / name).read_bytes() != (source / name).read_bytes():
            raise ArtifactError(f'Different packaged license: {name}')
    check_runtime_assets(target, source)
    for distribution in RUNTIME_DISTRIBUTIONS:
        directories = list(internal.glob(f'{distribution}-*.dist-info'))
        if len(directories) != 1 or not (directories[0] / 'METADATA').is_file():
            raise ArtifactError(f'Missing or duplicate package metadata: {distribution}')
    metadata = next(internal.glob(f'{DIST}-*.dist-info/METADATA'))
    check_metadata(metadata.read_bytes(), version)


def assemble_runtime(source, mode):
    source = safe_output(source, (ROOT,))
    bundle = safe_output(source / 'dist/electronicload-tool', (source,))
    if mode == 'bundle':
        stage_runtime_assets(source, bundle)
    elif mode == 'desktop':
        desktop_dist = safe_output(source / 'dist/desktop', (source,))
        target = safe_output(desktop_dist / 'win-unpacked', (source,))
        if not target.is_dir():
            raise ArtifactError('Electron directory build did not produce win-unpacked')
        if any('portable' in p.name.lower() for p in desktop_dist.rglob('*.exe')):
            raise ArtifactError('Unexpected portable executable')
        # The source bundle is already complete. Python copies its entire tree,
        # including hidden files, with the same path semantics as ZIP validation.
        if any(linked(path) for root in (bundle, target) for path in root.rglob('*')):
            raise ArtifactError('Linked Desktop assembly input')
        shutil.copytree(bundle, target, dirs_exist_ok=True)
        check_layout(target, version_of(source), source)
    else:
        raise ValueError('Unknown runtime assembly mode')


def run(*args, cwd=None, log=None, expected_exit=0, timeout=1800):
    command = [str(arg) for arg in args]
    cwd = ROOT if cwd is None else cwd
    actions = os.environ.get('GITHUB_ACTIONS') == 'true'
    if actions:
        label = Path(command[0]).name
        if '-m' in command:
            label += ' -m ' + command[command.index('-m') + 1]
        elif label.lower() == 'uv' and len(command) > 1:
            label += ' ' + command[1]
        else:
            script = next((Path(a).name for a in command[1:]
                           if a.endswith(('.ps1', '.py', '.mjs', '.cjs'))), None)
            if script:
                label += ' ' + script
        print('Run:', label, flush=True)
    else:
        print('Run:', subprocess.list2cmdline(command), flush=True)
    try:
        result = subprocess.run(command, cwd=cwd, check=False, capture_output=True,
                                encoding='utf-8', errors='replace', timeout=timeout, env=child_env())
    except subprocess.TimeoutExpired as exc:
        if log is not None:
            log.write_bytes((exc.stdout or b'') + b'\n--- stderr ---\n' + (exc.stderr or b''))
        raise
    if log is not None:
        log.write_text(result.stdout + '\n--- stderr ---\n' + result.stderr, encoding='utf-8')
    if result.returncode != expected_exit or (expected_exit and not result.stderr.strip()):
        if actions:
            # Only fixed, non-sensitive builder stage/failure markers are shared.
            # Keep raw subprocess output in the private log (when requested).
            for line in (result.stdout + '\n' + result.stderr).splitlines():
                if (re.fullmatch(
                        r'Release build (?:stage: (?:bundle-(?:environment|pyinstaller|notices|assets)'
                        r'|desktop-(?:npm-ci|npm-check|electron|assets))'
                        r'|failure: missing-or-duplicate-metadata-'
                        r'(?:electronicload_tool|pyvisa|fastapi|uvicorn|starlette|pydantic|anyio))',
                        line)
                        or re.fullmatch(r'Release artifact failure: [\w .:/()_-]{1,220}', line)
                        or re.fullmatch(r'Release smoke failure: \w+ at desktop_bundle_smoke\.py:\d+',
                                        line)
                        or re.fullmatch(r'Release operation failed \(\w+\) at \w+\.py:\d+', line)):
                    print(line, file=sys.stderr)
            print(f'{label}: exit {result.returncode}, expected {expected_exit}', file=sys.stderr)
        else:
            print(result.stdout, result.stderr, file=sys.stderr)
        if result.returncode and result.returncode != expected_exit:
            raise subprocess.CalledProcessError(result.returncode, command)
        raise RuntimeError(f'Unexpected exit {result.returncode}, expected {expected_exit}: {command}')
    if actions:
        print(f'{label}: exit {result.returncode}', flush=True)
    return result.stdout


def powershell(script, *args):
    return ('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', ROOT / 'scripts' / script, *args)


def clean_head(invoke=run):
    head = invoke('git', 'rev-parse', 'HEAD').strip()
    if invoke('git', 'status', '--porcelain', '--untracked-files=all').strip():
        raise ValueError('Release acceptance requires a clean committed HEAD')
    flags = invoke('git', 'ls-files', '-v').splitlines()
    if any(line[:1] == 'S' or line[:1].islower() for line in flags):
        raise ValueError('Hidden tracked-file changes are not allowed')
    return head


def snapshot(destination):
    names = run('git', 'ls-files', '-z').split('\0')
    for name in filter(None, names):
        source = ROOT / name
        if (not source.is_file() or linked(source)
                or not source.resolve().is_relative_to(ROOT.resolve())):
            raise ValueError('Unsafe or missing tracked source path')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def build(release_root, version, invoke=run, *, fixed_source=False, extracted=None):
    release_root = safe_output(release_root, (ROOT / 'release', ROOT / '.tmp_tests'))
    directory = safe_output(release_root / version, (ROOT / 'release', ROOT / '.tmp_tests'))
    directory.mkdir(parents=True, exist_ok=False)
    if fixed_source:
        temp_root = safe_output(Path('.tmp_tests'), (ROOT / '.tmp_tests',))
        temp_root.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix='release-', dir=temp_root) as temporary:
            source = Path(temporary) / 'source'
            source.mkdir()
            snapshot(source)
            if version_of(source) != version:
                raise ValueError('Snapshot version mismatch')
            build_from_source(source, directory, version, invoke, extracted)
    else:
        build_from_source(ROOT, directory, version, invoke, extracted)
    print(f'Release artifacts: {directory.relative_to(ROOT)}', flush=True)
    return directory


def package_zip(source, archive_path, root_name, destination):
    before = file_manifest(source)
    with zipfile.ZipFile(archive_path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(source, root_name)
        for path in sorted(source.rglob('*')):
            if linked(path):
                raise ValueError('Unexpected link in build output')
            archive.write(path, f'{root_name}/{path.relative_to(source).as_posix()}')
    target = extract_zip(archive_path, destination, root_name)
    if file_manifest(target) != before:
        raise ValueError('ZIP contents differ from actual build output')
    return target


def build_from_source(source, directory, version, invoke, extracted):
    invoke(sys.executable, '-m', 'build', source, '--outdir', directory)
    invoke(*powershell('build_desktop.ps1', '-SourceRoot', source))
    desktop = source / 'dist/desktop/win-unpacked'
    destination = extracted or safe_output(
        Path('.tmp_tests') / f'release-check-{uuid.uuid4().hex}', (ROOT / '.tmp_tests',))
    print('Validate ZIP against built Desktop', flush=True)
    target = package_zip(desktop, directory / names(version)[0], f'{TOOL}-{version}', destination)
    check_layout(target, version, source)
    if extracted is None:
        shutil.rmtree(destination)
    (directory / 'checksums.txt').write_text(''.join(f'{digest(directory / n)}  {n}\n'
                                                    for n in sorted(names(version))), encoding='utf-8')
    print('Validate release hashes and distribution metadata', flush=True)
    check_files(directory, version)
    check_distributions(directory, version)


def runtime_smoke(target, version, invoke=run, *, desktop=True, status_path=None):
    arguments = ['--desktop'] if desktop else []
    if status_path is not None:
        arguments.extend(['--status-file', status_path])
    invoke(sys.executable, ROOT / 'scripts/desktop_bundle_smoke.py', target,
           '--expected-version', version, *arguments)


def smoke_release(directory, version, destination, invoke=run):
    check_files(directory, version)
    check_distributions(directory, version)
    target = extract_zip(directory / names(version)[0], destination, f'{TOOL}-{version}')
    check_layout(target, version)
    runtime_smoke(target, version, invoke)


def locked_requirements(path, invoke):
    invoke('uv', 'export', '--locked', '--extra', 'webui', '--no-dev', '--no-emit-project',
           '--format', 'requirements-txt', '--output-file', path)


def required_tools(invoke):
    if (sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64')
            or struct.calcsize('P') != 8):
        raise ValueError('Windows x64 is required')
    if Path(sys.prefix).resolve() != (ROOT / '.venv').resolve():
        raise ValueError('Use the project .venv Python')
    invoke(sys.executable, '-I', '-c', 'import build, PyInstaller, tkinter; tkinter.Tcl()')
    invoke('node', '-e', 'const [a,b]=process.versions.node.split(".").map(Number); if(a<22||(a===22&&b<12))process.exit(1)')
    invoke('cmd.exe', '/d', '/c', 'npm.cmd', '--version')
    invoke('powershell.exe', '-NoProfile', '-Command', '$PSVersionTable.PSVersion.ToString()')
    invoke('pwsh', '-NoProfile', '-Command', '$PSVersionTable.PSVersion.ToString()')
    invoke('uv', '--version')
    try:
        invoke('uv', 'sync', '--check', '--locked', '--all-extras', '--python', sys.executable)
    except Exception:
        print('Synchronize with: uv sync --all-extras --locked --link-mode=copy', file=sys.stderr)
        raise


def full_test_profile(work, invoke=run):
    # All pytest tests use the repository's no-hardware fixture; the PowerShell
    # suite also blocks VISA in its CLI subprocesses. Node tests are standalone.
    invoke(sys.executable, '-E', '-s', '-m', 'pytest', 'tests', '-q', '-rs',
           '-p', 'no:cacheprovider', '--basetemp', work / 'pytest', timeout=5400)
    invoke('node', ROOT / 'tests/webui/test_frontend.mjs')
    invoke('node', '--test', ROOT / 'tests/webui/desktop-main.test.cjs')


def installed_smoke(artifact, directory, version, requirements, invoke):
    with TemporaryDirectory(prefix='electronicload-installed-') as cwd:
        smoke_environment(artifact, directory, Path(cwd), version, requirements, invoke)


def smoke_environment(artifact, directory, cwd, version, requirements, invoke):
    venv = directory / 'venv'
    invoke('uv', 'venv', '--python', sys.executable, venv, cwd=cwd)
    python = venv / 'Scripts/python.exe'
    cli = venv / f'Scripts/{TOOL}.exe'
    invoke('uv', 'pip', 'sync', '--python', python, '--link-mode', 'copy', requirements, cwd=cwd)
    invoke('uv', 'pip', 'install', '--no-deps', '--python', python, '--link-mode', 'copy',
           artifact, cwd=cwd)
    code = ('import importlib, importlib.metadata, pathlib, sys; '
            'assert importlib.metadata.version("electronicload-tool") == sys.argv[1]; '
            '[pathlib.Path(importlib.import_module(n).__file__).resolve().relative_to('
            'pathlib.Path(sys.prefix).resolve()) for n in '
            '("electronicload_tool_core", "electronicload_tool_cli", "electronicload_tool_webui")]')
    invoke(python, '-I', '-c', code, version, cwd=cwd)
    invoke(cli, '--help', cwd=cwd)
    invoke(cli, '--not-a-real-option', cwd=cwd, expected_exit=2)
    if invoke(cli, '--version', cwd=cwd).strip() != f'{TOOL} {version}':
        raise ValueError('Installed CLI version mismatch')
    manifest = json.loads(invoke(cli, 'manifest', '--json', cwd=cwd))
    if (manifest.get('tool_version') != version or manifest.get('schema_version') != 2
            or manifest['worker_protocol']['schema_versions'] != [3]
            or manifest['worker_protocol']['compatibility_policy'] != 'v3-only'):
        raise ValueError('Installed Manifest version or contract mismatch')
    for name in (f'{TOOL}-webui', f'{TOOL}-webui-launcher'):
        exe = venv / f'Scripts/{name}.exe'
        invoke(exe, '--help', cwd=cwd)
        if invoke(exe, '--version', cwd=cwd).strip() != f'{name} {version}':
            raise ValueError(f'Installed entry-point version mismatch: {name}')
    invoke(python, '-I', ROOT / 'tests/webui/installed_smoke.py', cwd=cwd)


def acceptance(output_root, mode='Auto'):
    base = safe_output(output_root, (ROOT / '.tmp_tests',))
    directory = base / f'run-{uuid.uuid4().hex}'
    directory.mkdir(parents=True, exist_ok=False)
    steps = [{'name': name, 'result': 'NOT RUN', 'exit_code': None, 'duration_ms': None}
             for name in STEPS]
    report = {'schema_version': 1, 'kind': f'{TOOL}-release-acceptance', 'ok': False,
              'acceptance_mode': 'committed-clean-head', 'hardware_touched': False,
              'source_commit': None, 'project_version': None, 'steps': steps,
              'test_mode': mode, 'test_evidence': None, 'artifact_hashes': None,
              'runtime_smoke': {name: 'NOT RUN' for name in ('cli', 'worker', 'host')}}
    commands = 0
    actions = os.environ.get('GITHUB_ACTIONS') == 'true'
    cache = None
    extracted = directory / 'Windows smoke 測試'
    requirements = directory / 'requirements.txt'

    def invoke(*args, **kwargs):
        nonlocal commands
        commands += 1
        return run(*args, log=directory / f'command-{commands:03}.txt', **kwargs)

    def execute(name):
        nonlocal cache
        if name == 'git-source':
            cache = safe_output(Path('.tmp_tests/release_test_evidence.json'), (ROOT / '.tmp_tests',))
            if not actions and mode == 'Full':
                cache.unlink(missing_ok=True)
            report['source_commit'] = clean_head(invoke)
        elif name == 'required-tools':
            required_tools(invoke)
        elif name == 'versions':
            report['project_version'] = version_of()
        elif name == 'tests':
            def full():
                full_test_profile(directory, invoke)
                if clean_head(invoke) != report['source_commit']:
                    raise ValueError('Test source changed')
            report['test_evidence'] = select_evidence(
                report['source_commit'], mode, cache, full, actions=actions)
        elif name == 'build-release':
            if clean_head(invoke) != report['source_commit']:
                raise ValueError('Source changed before build')
            release = build(directory / 'release', report['project_version'], invoke,
                            fixed_source=True, extracted=extracted)
            report['artifact_hashes'] = original_hashes(release, report['project_version'])
        elif name == 'release-layout':
            version = report['project_version']
            release = directory / 'release' / version
            check_files(release, version, accepted_hashes=report['artifact_hashes'])
            target = extracted / f'{TOOL}-{version}'
            status_path = directory / 'runtime-smoke.json'
            try:
                runtime_smoke(target, version, invoke, status_path=status_path)
            finally:
                if status_path.is_file():
                    report['runtime_smoke'] = json.loads(status_path.read_text(encoding='utf-8'))
            if report['runtime_smoke'] != {'cli': 'PASS', 'worker': 'PASS', 'host': 'PASS'}:
                raise ValueError('Runtime smoke evidence is incomplete')
            locked_requirements(requirements, invoke)
        elif name in ('wheel-install', 'sdist-install'):
            version = report['project_version']
            path = directory / name
            path.mkdir()
            artifact = names(version)[1 if name == 'wheel-install' else 2]
            installed_smoke(directory / 'release' / version / artifact, path, version,
                            requirements, invoke)
        elif name == 'preflight':
            invoke(*powershell('preflight-cli.ps1'))
        elif name == 'source-unchanged':
            if clean_head(invoke) != report['source_commit']:
                raise ValueError('Git HEAD changed during acceptance')
            release = directory / 'release' / report['project_version']
            check_files(release, report['project_version'], accepted_hashes=report['artifact_hashes'])

    try:
        for step in steps:
            start = time.monotonic()
            try:
                execute(step['name'])
                step.update(result='PASS', exit_code=0)
            except Exception as exc:
                error = (str(exc) if isinstance(exc, CiFailure) else
                         f"{step['name']} failed ({type(exc).__name__}); see local logs")
                step.update(result='FAIL', exit_code=getattr(exc, 'returncode', 1), error=error)
                (directory / 'failure.txt').write_text(str(exc) + '\n', encoding='utf-8')
                raise
            finally:
                step['duration_ms'] = round((time.monotonic() - start) * 1000)
        report['ok'] = True
    finally:
        (directory / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        summary = [f'# {TOOL} Release Acceptance', '', f'Result: {"PASS" if report["ok"] else "FAIL"}',
                   f'Commit: {report["source_commit"]}', f'Version: {report["project_version"]}',
                   'Hardware touched: false', f'Test mode: {mode}',
                   f'Evidence: {report["test_evidence"]}', '']
        summary.extend(f'- {s["name"]}: {s["result"]}' +
                       (f' — {s["error"]}' if s.get('error') else '') for s in steps)
        summary.extend(['', '## Runtime smoke', *[f'- {k}: {v}'
                        for k, v in report['runtime_smoke'].items()], '', '## Artifacts',
                        *[f'- {k}: {v}' for k, v in (report['artifact_hashes'] or {}).items()]])
        (directory / 'summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
        print(f'Acceptance report: {directory.relative_to(ROOT) / "report.json"}', flush=True)


def packaging_smoke(work, version):
    work = safe_output(work, (ROOT / '.tmp_tests',))
    work.mkdir(parents=True, exist_ok=False)
    head = clean_head()
    required_tools(run)
    extracted = work / 'Windows smoke 測試'
    directory = build(work / 'release', version, fixed_source=True, extracted=extracted)
    hashes = original_hashes(directory, version)
    runtime_smoke(extracted / f'{TOOL}-{version}', version)
    requirements = work / 'requirements.txt'
    locked_requirements(requirements, run)
    for label, name in zip(('wheel-install', 'sdist-install'), names(version)[1:]):
        path = work / label
        path.mkdir()
        installed_smoke(directory / name, path, version, requirements, run)
    run(*powershell('preflight-cli.ps1'))
    if clean_head() != head:
        raise ValueError('Source changed during packaging smoke')
    check_files(directory, version, accepted_hashes=hashes)


def ordinary_zip(mode, destination, version):
    source = ROOT / ('dist/electronicload-tool' if mode == 'bundle'
                     else 'dist/desktop/win-unpacked')
    destination = safe_output(destination, (ROOT / '.tmp_tests',))
    destination.mkdir(parents=True, exist_ok=False)
    work = safe_output(Path('.tmp_tests') / f'Windows smoke 測試-{uuid.uuid4().hex}',
                       (ROOT / '.tmp_tests',))
    target = package_zip(source, destination / f'{TOOL}-{mode}-windows-x64.zip', TOOL, work)
    runtime_smoke(target, version, desktop=mode == 'desktop')


def validate_report(report, version, commit, mode=None):
    repository = os.environ.get('GITHUB_REPOSITORY', 'tom758258/electronicload-tool')
    if (type(report.get('schema_version')) is not int or report['schema_version'] != 1
            or report.get('kind') != f'{TOOL}-release-acceptance'
            or report.get('ok') is not True or report.get('hardware_touched') is not False
            or report.get('acceptance_mode') != 'committed-clean-head'
            or report.get('source_commit') != commit or report.get('project_version') != version
            or (mode is not None and report.get('test_mode') != mode)
            or not valid_evidence(report.get('test_evidence'), commit, report.get('test_mode'),
                                  repository=repository)
            or report.get('runtime_smoke') != {'cli': 'PASS', 'worker': 'PASS', 'host': 'PASS'}
            or [s['name'] for s in report['steps']] != list(STEPS)
            or any(s['result'] != 'PASS' or type(s['exit_code']) is not int or s['exit_code'] != 0
                   for s in report['steps'])):
        raise ValueError('Acceptance report did not pass for this version and commit')
    hashes = report.get('artifact_hashes')
    if (not isinstance(hashes, dict) or set(hashes) != {*names(version), 'checksums.txt'}
            or any(not isinstance(v, str) or not re.fullmatch(r'[0-9a-f]{64}', v)
                   for v in hashes.values())):
        raise ValueError('Invalid original acceptance hashes')
    return hashes


def verify_accepted(directory, report_path, version, commit, mode=None):
    if any(linked(p) for p in (report_path, *report_path.parents)) or not report_path.is_file():
        raise ValueError('Expected a regular acceptance report')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    hashes = validate_report(report, version, commit, mode)
    check_files(directory, version, accepted_hashes=hashes)
    return hashes


def accepted_directory(output_root, version, commit, mode=None):
    runs = list(output_root.iterdir())
    if (len(runs) != 1 or not runs[0].is_dir() or linked(runs[0])
            or not runs[0].name.startswith('run-')):
        raise ValueError('Expected exactly one acceptance run')
    directory = safe_output(runs[0] / 'release' / version, (ROOT / '.tmp_tests',))
    hashes = verify_accepted(directory, runs[0] / 'report.json', version, commit, mode)
    return directory, hashes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('build', 'acceptance', 'smoke', 'stage', 'verify-assets',
                                         'full-tests', 'packaging-smoke', 'ordinary-zip', 'assemble-runtime'))
    parser.add_argument('--release-root', type=Path, default=Path('release'))
    parser.add_argument('--output-root', type=Path, default=Path('.tmp_tests/release_acceptance'))
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--commit')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--test-mode', choices=('Auto', 'Full'))
    parser.add_argument('--build-mode', choices=('bundle', 'desktop'))
    parser.add_argument('--source-root', type=Path, default=ROOT)
    args = parser.parse_args()
    if args.mode == 'assemble-runtime':
        if not args.build_mode:
            parser.error('assemble-runtime requires --build-mode')
        assemble_runtime(args.source_root, args.build_mode)
        return
    if args.mode in ('smoke', 'verify-assets') and args.directory is None:
        parser.error('--directory is required')
    if args.mode in ('smoke', 'stage') and args.destination is None:
        parser.error('--destination is required')
    if args.mode == 'stage' and not args.commit and args.directory is None:
        parser.error('stage requires --directory or --commit')
    if args.mode == 'acceptance':
        acceptance(args.output_root, args.test_mode or 'Auto')
        return
    version = version_of()
    if args.mode == 'full-tests':
        head = clean_head()
        required_tools(run)
        work = safe_output(args.output_root, (ROOT / '.tmp_tests',))
        work.mkdir(parents=True, exist_ok=False)
        full_test_profile(work)
        if clean_head() != head:
            raise ValueError('Test source changed')
    elif args.mode == 'packaging-smoke':
        packaging_smoke(args.output_root, version)
    elif args.mode == 'ordinary-zip':
        if not args.build_mode or args.destination is None:
            parser.error('ordinary-zip requires --build-mode and --destination')
        ordinary_zip(args.build_mode, args.destination, version)
    elif args.mode == 'build':
        if (sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64')
                    or struct.calcsize('P') != 8):
            parser.error('Windows x64 is required for release build')
        build(args.release_root, version)
    elif args.mode == 'smoke':
        smoke_release(args.directory, version, safe_output(args.destination, (ROOT / '.tmp_tests',)))
    elif args.mode == 'verify-assets':
        if args.report is not None:
            if not args.commit or not args.test_mode:
                parser.error('report verification requires --commit and --test-mode')
            if run('git', 'rev-parse', 'HEAD').strip() != args.commit:
                raise ValueError('Action commit does not match checkout')
            verify_accepted(args.directory, args.report, version, args.commit, args.test_mode)
        elif args.commit or args.test_mode:
            parser.error('--commit and --test-mode require --report')
        else:
            check_files(args.directory, version)
    else:
        if args.commit:
            if run('git', 'rev-parse', 'HEAD').strip() != args.commit:
                raise ValueError('Action commit does not match checkout')
            source, hashes = accepted_directory(
                safe_output(args.output_root, (ROOT / '.tmp_tests',)), version,
                args.commit, args.test_mode)
        else:
            source = args.directory
            hashes = original_hashes(source, version)
        destination = safe_output(args.destination, (ROOT / '.tmp_tests',))
        destination.mkdir(parents=True, exist_ok=False)
        for name in (*names(version), 'checksums.txt'):
            shutil.copyfile(source / name, destination / name)
        check_files(destination, version, accepted_hashes=hashes)


def configure_console():
    # Windows redirected streams may use a legacy code page. Keep paths intact
    # for subprocesses and reports, but escape unsupported characters in logs.
    sys.stdout.reconfigure(errors='backslashreplace')
    sys.stderr.reconfigure(errors='backslashreplace')


if __name__ == '__main__':
    configure_console()
    try:
        main()
    except Exception as exc:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            if isinstance(exc, ArtifactError):
                message = str(exc)
                if re.fullmatch(r'[\w .:/()_-]{1,220}', message):
                    print(f'Release artifact failure: {message}', file=sys.stderr)
                else:
                    print('Release artifact failure: invalid artifact structure', file=sys.stderr)
            else:
                frame = traceback.extract_tb(exc.__traceback__)[-1]
                print(f'Release operation failed ({type(exc).__name__}) at '
                      f'{Path(frame.filename).name}:{frame.lineno}', file=sys.stderr)
            sys.exit(1)
        raise
