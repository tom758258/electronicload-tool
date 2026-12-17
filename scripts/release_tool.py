"""Maintainer-only Windows release build, artifact validation and offline acceptance."""
from __future__ import annotations

import argparse
import configparser
from email.parser import BytesParser
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import time
import traceback
import uuid
import zipfile

try:
    from . import release_builders as builders
except ImportError:  # Running as scripts/release_tool.py puts scripts/ on sys.path.
    import release_builders as builders

ROOT = Path(__file__).resolve().parents[1]
TOOL = 'electronicload-tool'
DIST = 'electronicload_tool'
# Formal acceptance only: the complete no-hardware suite runs exactly once,
# in this order, before any formal build.  Daily CI never runs it.
STEPS = ('git-source', 'required-tools', 'versions', 'tests', 'build-release',
         'release-layout', 'wheel-install', 'sdist-install', 'preflight',
         'source-unchanged')
FULL_TEST_COMMAND = ('-E', '-s', '-m', 'pytest', 'tests', '-q', '-rs',
                     '-m', 'not hardware', '-p', 'no:cacheprovider')
NODE_CHECKS = (('tests/webui/test_frontend.mjs',),
               ('--test', 'tests/webui/desktop-main.test.cjs'))
# Registered model with the synthetic resource the offline script tests use;
# PlanOnly validates planned requests without VISA or hardware access.
PLAN_ONLY = ('-Target', 'itech-it8812c', '-Resource',
             'USB0::0xFFFF::0x0001::SYNTHETIC::INSTR', '-PlanOnly')
EXES = {'Electronic Load Tool.exe', 'electronicload-tool.exe',
        'electronicload-tool-webui-launcher.exe', 'electronicload-tool-webui-host.exe'}


def version_of(root=None):
    root = ROOT if root is None else root
    try:
        text = (root / 'pyproject.toml').read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError('Invalid project metadata: pyproject.toml') from exc
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    if not version or not re.fullmatch(r'[0-9][A-Za-z0-9.!+_-]*', version[1]):
        raise ValueError('Invalid project version')
    value = version[1]
    try:
        desktop = json.loads((root / 'desktop/package.json').read_text(encoding='utf-8'))
        lock = json.loads((root / 'desktop/package-lock.json').read_text(encoding='utf-8'))
        versions = (desktop['version'], lock['version'], lock['packages']['']['version'])
    except (ValueError, KeyError, TypeError, OSError) as exc:
        # JSON/Unicode decode errors are ValueErrors; a structurally wrong
        # package file must fail the same clean way, without a traceback.
        raise ValueError('Invalid desktop package metadata') from exc
    if any(v != value for v in versions):
        raise ValueError('Python and Electron package/lock versions must match')
    return value


def names(version):
    return (f'{TOOL}-{version}-windows-x64.zip', f'{DIST}-{version}-py3-none-any.whl',
            f'{DIST}-{version}.tar.gz')


linked = builders.linked


def safe_output(path, bases):
    path = Path(os.path.abspath(ROOT / path))
    if not any(path == base or base in path.parents for base in bases):
        raise ValueError(f'Output must remain inside allowed directories: {path}')
    for item in (path, *path.parents):
        if (item.exists() or item.is_symlink()) and linked(item):
            raise ValueError(f'Output cannot traverse links: {item}')
    return path


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check_files(directory, version):
    payloads = set(names(version))
    entries = list(directory.iterdir())
    if {p.name for p in entries} != payloads | {'checksums.txt'} or any(
            not p.is_file() or linked(p) or not p.stat().st_size for p in entries):
        raise ValueError('Release must contain exactly four non-empty regular files')
    hashes = {}
    try:
        checksum_lines = (directory / 'checksums.txt').read_text(
            encoding='utf-8').splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError('Invalid checksums.txt encoding') from exc
    for line in checksum_lines:
        match = re.fullmatch(r'([0-9a-fA-F]{64})  (.+)', line)
        if not match or match[2] in hashes:
            raise ValueError('Invalid or duplicate checksum entry')
        hashes[match[2]] = match[1].lower()
    if set(hashes) != payloads:
        raise ValueError('Checksum entries must cover exactly the three distributables')
    for name, expected in hashes.items():
        if digest(directory / name) != expected:
            raise ValueError(f'SHA-256 mismatch: {name}')
    return hashes


def check_metadata(data, version):
    metadata = BytesParser().parsebytes(data)
    if metadata['Name'] != TOOL or metadata['Version'] != version:
        raise ValueError('Distribution identity or version mismatch')


def check_package_metadata(data, version):
    check_metadata(data, version)
    metadata = BytesParser().parsebytes(data)
    if (metadata['Requires-Python'] != '>=3.10' or metadata['License-Expression'] != 'MIT'
            or not {'LICENSE', 'THIRD_PARTY_NOTICES.txt'}.issubset(
                metadata.get_all('License-File', []))):
        raise ValueError('Unexpected Python requirement or license metadata')
    requirements = metadata.get_all('Requires-Dist', [])
    runtime = [r for r in requirements if ';' not in r]
    if runtime != ['pyvisa>=1.14']:
        raise ValueError('Unexpected base runtime dependencies')
    if set(metadata.get_all('Provides-Extra', [])) != {'webui', 'all', 'dev'}:
        raise ValueError('Unexpected optional dependency groups')


def check_distributions(directory, version, source_root=None):
    source = ROOT if source_root is None else Path(source_root)
    _, wheel, sdist = names(version)
    # A damaged artifact is a validation failure, not a crash: archive,
    # config and decode errors become a clean ValueError naming only the
    # file, so no traceback or local path reaches the outer log.
    try:
        with zipfile.ZipFile(directory / wheel) as archive:
            metadata = f'{DIST}-{version}.dist-info/METADATA'
            if [n for n in archive.namelist()
                    if n.endswith('.dist-info/METADATA')] != [metadata]:
                raise ValueError('Unexpected wheel metadata layout')
            check_package_metadata(archive.read(metadata), version)
            for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
                if archive.read(f'{DIST}-{version}.dist-info/licenses/{name}') != (source / name).read_bytes():
                    raise ValueError(f'Missing or different wheel license: {name}')
            config = configparser.ConfigParser()
            config.read_string(archive.read(
                f'{DIST}-{version}.dist-info/entry_points.txt').decode('utf-8'))
            expected = {TOOL: f'{DIST}_cli.cli:main',
                        f'{TOOL}-webui': f'{DIST}_webui.server:main',
                        f'{TOOL}-webui-launcher': f'{DIST}_webui.launcher:main'}
            if dict(config['console_scripts']) != expected:
                raise ValueError('Unexpected wheel console entry points')
            for package in (f'{DIST}_core', f'{DIST}_cli', f'{DIST}_webui'):
                if f'{package}/__init__.py' not in archive.namelist():
                    raise ValueError(f'Missing wheel package: {package}')
    except (zipfile.BadZipFile, KeyError, configparser.Error,
            UnicodeDecodeError, EOFError, OSError) as exc:
        raise ValueError(f'Invalid distribution artifact: {wheel}') from exc
    try:
        with tarfile.open(directory / sdist) as archive:
            root = f'{DIST}-{version}'
            if {n.split('/')[0] for n in archive.getnames()} != {root}:
                raise ValueError('Unexpected sdist root')
            for name in ('PKG-INFO', 'LICENSE', 'THIRD_PARTY_NOTICES.txt'):
                stream = archive.extractfile(f'{root}/{name}')
                if stream is None:
                    raise ValueError(f'Missing sdist member: {name}')
                with stream:
                    data = stream.read()
                if name == 'PKG-INFO':
                    check_package_metadata(data, version)
                elif data != (source / name).read_bytes():
                    raise ValueError(f'Missing or different sdist license: {name}')
    except (tarfile.TarError, KeyError, EOFError, OSError) as exc:
        raise ValueError(f'Invalid distribution artifact: {sdist}') from exc

def file_manifest(directory):
    result = {}
    for path in directory.rglob('*'):
        if linked(path):
            raise ValueError(f'Unexpected link: {path}')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = digest(path)
    return result


def extract_zip(archive_path, destination, root_name):
    if destination.exists():
        raise ValueError('Extraction directory must be fresh')
    try:
        archive = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, EOFError, OSError) as exc:
        raise ValueError(f'Invalid ZIP archive: {Path(archive_path).name}') from exc
    with archive:
        seen = set()
        for member in archive.infolist():
            name = member.filename.rstrip('/')
            parts = name.split('/')
            if (member.orig_filename != member.filename or '\x00' in member.orig_filename
                    or parts[0] != root_name or (len(parts) == 1 and not member.is_dir())
                    or any(not p or p in ('.', '..') or ':' in p or '\\' in p
                           or p.endswith((' ', '.')) or any(c in p for c in '<>|?*"') for p in parts)
                    or name.casefold() in seen
                    or stat.S_ISLNK(member.external_attr >> 16)):
                raise ValueError(f'Invalid ZIP member: {member.filename}')
            seen.add(name.casefold())
        destination.mkdir(parents=True)
        try:
            archive.extractall(destination)
        except (zipfile.BadZipFile, EOFError, RuntimeError) as exc:
            raise ValueError(
                f'Invalid ZIP archive: {Path(archive_path).name}') from exc
    target = destination / root_name
    if list(destination.iterdir()) != [target] or not target.is_dir():
        raise ValueError('ZIP must have exactly one versioned application directory')
    return target


def check_layout(target, version, source_root=None):
    source = ROOT if source_root is None else Path(source_root)
    internal = target / '_internal'
    if {p.name for p in target.glob('*.exe')} != EXES:
        raise ValueError('Desktop root must contain exactly four application EXEs')
    if list(target.rglob('_internal')) != [internal] or not internal.is_dir():
        raise ValueError('Expected one shared _internal directory')
    libraries = list(target.rglob('python*.dll'))
    if (not libraries or any(p.parent != internal for p in libraries)
            or (target / 'resources/backend').exists()
            or any('portable' in p.name.lower() for p in target.rglob('*.exe'))):
        raise ValueError('Unexpected runtime layout')
    for relative in ('LICENSE', 'THIRD_PARTY_NOTICES.txt', 'LICENSE.electron.txt',
                     'LICENSES.chromium.html', 'resources/app.asar'):
        if not (target / relative).is_file():
            raise ValueError(f'Missing {relative}')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        if (target / name).read_bytes() != (source / name).read_bytes():
            raise ValueError(f'Different packaged license: {name}')
    for owner in (f'{DIST}_cli/help', f'{DIST}_webui/static'):
        origin = source / 'src' / owner
        expected = file_manifest(origin)
        if not expected or file_manifest(internal / owner) != expected or (target / owner).exists():
            raise ValueError(f'Missing, duplicated or different packaged assets: {owner}')
    metadata = list(internal.glob(f'{DIST}-*.dist-info/METADATA'))
    if len(metadata) != 1:
        raise ValueError('Missing or duplicate frozen distribution metadata')
    check_metadata(metadata[0].read_bytes(), version)


def run(*args, cwd=ROOT, log=None, expected_exit=0, env=None, timeout=1800):
    command = [str(arg) for arg in args]
    if log is None:
        print('Run:', subprocess.list2cmdline(command), flush=True)
    else:
        # Formal acceptance: the shareable outer log gets only a safe
        # summary; the command line and raw output stay in the local log.
        print(f'Run: {Path(command[0]).name} '
              f'(raw output in local {log.name})', flush=True)
    try:
        result = subprocess.run(command, cwd=cwd, env=env, check=False, capture_output=True,
                                encoding='utf-8', errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        if log is not None:
            log.write_bytes((exc.stdout or b'') + b'\n--- stderr ---\n' + (exc.stderr or b''))
            print(f'Command timed out; raw output saved to local {log.name}.',
                  file=sys.stderr)
        # Never let the raw TimeoutExpired escape: its message carries the
        # full argv and local paths into the outer traceback.  The raw
        # output stays in the local log; callers get a safe summary only.
        raise RuntimeError(
            f'Command timed out after {timeout} seconds'
            + (f'; raw output saved to local {log.name}.' if log is not None
               else '.')) from None
    if log is not None:
        log.write_text(result.stdout + '\n--- stderr ---\n' + result.stderr, encoding='utf-8')
    if result.returncode != expected_exit or (expected_exit and not result.stderr.strip()):
        if log is None:
            print(result.stdout, result.stderr, file=sys.stderr)
        else:
            print(f'Command failed ({result.returncode}); '
                  f'raw output saved to local {log.name}.', file=sys.stderr)
        if result.returncode and result.returncode != expected_exit:
            raise subprocess.CalledProcessError(result.returncode, command)
        detail = '' if log is not None else f': {command}'
        raise RuntimeError(f'Unexpected exit {result.returncode}, '
                           f'expected {expected_exit}{detail}')
    return result.stdout


def powershell(script, *args):
    # Validation scripts run from the clean checkout, as in the Meters
    # Golden Standard: they locate the project .venv relative to their own
    # path, which the source snapshot does not contain.  The snapshot is
    # for building the artifacts; clean-HEAD checks before and after the
    # acceptance keep the checkout identical to the accepted commit.
    return ('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', ROOT / 'scripts' / script, *args)


def archive_directory(directory, destination, root_name):
    """Zip one built directory under a single root, refusing links/overwrite."""
    directory = Path(directory)
    if not root_name or any(char in root_name for char in '/\\:') or root_name in ('.', '..'):
        raise ValueError(f'Invalid archive root name: {root_name}')
    if not directory.is_dir() or linked(directory):
        raise ValueError(f'Built directory not found: {directory}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(directory, root_name)
        for path in sorted(directory.rglob('*')):
            if linked(path):
                raise ValueError(f'Unexpected link: {path}')
            archive.write(path, f'{root_name}/{path.relative_to(directory).as_posix()}')
    return destination


def build(release_root, version, invoke=run, source_root=None, *, formal=False):
    """Ordinary/formal release build; formal passes its one source snapshot."""
    source = ROOT if source_root is None else Path(source_root)
    release_root = safe_output(release_root, (ROOT / 'release', ROOT / '.tmp_tests'))
    directory = release_root / version
    directory.mkdir(parents=True, exist_ok=False)
    invoke(sys.executable, '-m', 'build', '--outdir', directory, cwd=source)
    desktop = builders.build_desktop(source, invoke, formal=formal)
    check_layout(desktop, version, source)
    before = file_manifest(desktop)
    zip_name, _, _ = names(version)
    root_name = f'{TOOL}-{version}'
    archive_directory(desktop, directory / zip_name, root_name)
    scratch = safe_output(Path('.tmp_tests') / f'release-check-{uuid.uuid4().hex}',
                          (ROOT / '.tmp_tests',))
    try:
        target = extract_zip(directory / zip_name, scratch, root_name)
        if file_manifest(target) != before:
            raise ValueError('ZIP contents differ from actual desktop output')
    finally:
        if scratch.exists():
            builders.safe_remove_owned(scratch, ROOT)
    (directory / 'checksums.txt').write_text(''.join(f'{digest(directory / n)}  {n}\n'
                                                    for n in sorted(names(version))),
                                             encoding='utf-8')
    check_files(directory, version)
    check_distributions(directory, version, source)
    print('Release artifacts built.' if formal
          else f'Release artifacts: {directory}', flush=True)
    return directory


def launcher_version_check(target, invoke):
    # Windowed executable: --version exits before any GUI; only the exit
    # code is meaningful because its standard streams may be detached.
    invoke(target / f'{TOOL}-webui-launcher.exe', '--version', cwd=target)


def smoke_release(directory, version, destination, invoke=run, *, basic=False,
                  source_root=None):
    """Deep formal smoke, or the basic packaging smoke daily CI may run.

    Formal acceptance passes its source snapshot so layout, license and
    asset comparisons and the deep smoke script itself all read the
    snapshot, never the original checkout.
    """
    source = ROOT if source_root is None else Path(source_root)
    check_files(directory, version)
    check_distributions(directory, version, source)
    target = extract_zip(directory / names(version)[0], destination, f'{TOOL}-{version}')
    check_layout(target, version, source)
    if basic:
        invoke(target / f'{TOOL}.exe', '--help', cwd=target)
    else:
        invoke(sys.executable, source / 'scripts/desktop_bundle_smoke.py',
               target, '--desktop')
    launcher_version_check(target, invoke)
    if invoke(target / f'{TOOL}.exe', '--version', cwd=target).strip() != f'{TOOL} {version}':
        raise ValueError('Frozen CLI version mismatch')


def smoke_archive(archive, source, destination, root_name, invoke=run, *, desktop=False):
    """Extract a bundle/desktop ZIP, compare it with its source, and smoke it."""
    target = extract_zip(archive, destination, root_name)
    if file_manifest(target) != file_manifest(source):
        raise ValueError('ZIP contents differ from the built directory')
    arguments = [sys.executable, ROOT / 'scripts/desktop_bundle_smoke.py', target]
    if desktop:
        arguments.append('--desktop')
    invoke(*arguments)
    launcher_version_check(target, invoke)
    return target


def locked_requirements(directory, invoke, source_root=None):
    """Export hashed runtime requirements and the locked sdist build backend.

    Both come from this checkout's ``uv.lock``; clean installs sync them with
    ``--require-hashes`` and then install the actual artifact with
    ``--no-deps`` so nothing is re-resolved.
    """
    source = ROOT if source_root is None else Path(source_root)
    runtime = directory / 'requirements.txt'
    invoke('uv', 'export', '--locked', '--extra', 'webui', '--no-dev',
           '--no-emit-project', '--format', 'requirements-txt',
           '--output-file', runtime, cwd=source)
    development = directory / 'requirements-dev.txt'
    invoke('uv', 'export', '--locked', '--extra', 'dev', '--no-emit-project',
           '--format', 'requirements-txt', '--output-file', development, cwd=source)
    backend = directory / 'requirements-build-backend.txt'
    backend.write_text(setuptools_requirement(development.read_text(encoding='utf-8')),
                       encoding='utf-8')
    return runtime, backend


def setuptools_requirement(exported):
    """Extract the locked setuptools stanza, dropping its platform marker.

    The marker only records why setuptools entered the lock (a Windows-only
    development dependency); the sdist install explicitly wants that exact
    hashed build backend on the acceptance machine.
    """
    lines = exported.splitlines()
    for index, line in enumerate(lines):
        if line.startswith('setuptools=='):
            stanza = [line.split(' ;')[0].strip() + ' \\']
            for following in lines[index + 1:]:
                if following.startswith((' ', '\t')):
                    stanza.append(following)
                else:
                    break
            if not any('--hash=sha256:' in item for item in stanza):
                raise ValueError('Locked setuptools requirement has no hash')
            return '\n'.join(stanza) + '\n'
    raise ValueError('Locked setuptools requirement not found in uv.lock export')


def installed_smoke(artifact, directory, version, invoke, requirements=None,
                    source_root=None):
    with TemporaryDirectory(prefix='electronicload-installed-') as cwd:
        smoke_environment(artifact, directory, Path(cwd), version, invoke, requirements,
                          source_root=source_root)


def smoke_environment(artifact, directory, cwd, version, invoke, requirements=None,
                      source_root=None):
    # Commands run from outside the source tree, so every path must be
    # absolute before it is handed to a subprocess there.
    artifact = Path(os.path.abspath(artifact))
    directory = Path(os.path.abspath(directory))
    if requirements is None:
        requirements = locked_requirements(directory, invoke)
    runtime, backend = (Path(os.path.abspath(path)) for path in requirements)
    venv = directory / 'venv'
    invoke('uv', 'venv', '--python', sys.executable, venv, cwd=cwd)
    scripts = venv / ('Scripts' if sys.platform == 'win32' else 'bin')
    suffix = '.exe' if sys.platform == 'win32' else ''
    python = scripts / f'python{suffix}'
    cli = scripts / f'{TOOL}{suffix}'
    invoke('uv', 'pip', 'sync', '--require-hashes', '--python', python,
           '--link-mode', 'copy', runtime, cwd=cwd)
    install = ['uv', 'pip', 'install', '--no-deps', '--python', python,
               '--link-mode', 'copy']
    if str(artifact).endswith('.tar.gz'):
        # Build the sdist with the locked backend already in the environment
        # instead of letting build isolation fetch an unpinned one.
        invoke('uv', 'pip', 'install', '--require-hashes', '--no-deps',
               '--python', python, '--link-mode', 'copy', '-r', backend, cwd=cwd)
        install.append('--no-build-isolation')
    invoke(*install, artifact, cwd=cwd)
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
    try:
        manifest = json.loads(invoke(cli, 'manifest', '--json', cwd=cwd))
        protocol = manifest['worker_protocol']
        manifest_ok = (manifest.get('tool_version') == version
                       and manifest.get('schema_version') == 2
                       and protocol['schema_versions'] == [3]
                       and protocol['compatibility_policy'] == 'v3-only')
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError('Installed Manifest is not valid JSON data') from exc
    if not manifest_ok:
        raise ValueError('Installed Manifest version or contract mismatch')
    for name in (f'{TOOL}-webui', f'{TOOL}-webui-launcher'):
        exe = scripts / f'{name}{suffix}'
        invoke(exe, '--help', cwd=cwd)
        if invoke(exe, '--version', cwd=cwd).strip() != f'{name} {version}':
            raise ValueError(f'Installed entry-point version mismatch: {name}')
    source = ROOT if source_root is None else Path(source_root)
    invoke(python, '-I', source / 'tests/webui/installed_smoke.py', cwd=cwd)


def extract_snapshot(archive_path, destination):
    """Extract a git archive, rejecting links and escaping members."""
    destination.mkdir(parents=True, exist_ok=False)
    try:
        with tarfile.open(archive_path) as archive:
            for member in archive.getmembers():
                parts = member.name.rstrip('/').split('/')
                if (member.issym() or member.islnk()
                        or member.name.startswith('/')
                        or any(part in ('', '.', '..') or ':' in part
                               or '\\' in part for part in parts)):
                    raise ValueError(
                        f'Invalid source snapshot member: {member.name}')
            # Explicit filter where supported: members are already
            # validated above, and 'tar' keeps the git archive modes
            # (including executable bits) without the deprecation
            # warning an unfiltered extractall emits into the outer
            # log.  Older supported Python patch releases have no
            # filter parameter (and no such warning), so detect the
            # capability instead of guessing from the version.
            if 'filter' in inspect.signature(archive.extractall).parameters:
                archive.extractall(destination, filter='tar')
            else:
                archive.extractall(destination)
    except (tarfile.TarError, EOFError) as exc:
        raise ValueError('Invalid source snapshot archive') from exc
    return destination


def create_snapshot(directory, commit, invoke):
    """One dedicated source snapshot of the accepted commit for all builders."""
    archive_path = directory / 'source.tar'
    invoke('git', 'archive', '--format=tar', f'--output={archive_path}', commit)
    source = extract_snapshot(archive_path, directory / 'source')
    archive_path.unlink()
    for relative in ('scripts/electronicload-tool-windows.spec',
                     'src/electronicload_tool_cli/help',
                     'src/electronicload_tool_webui/static',
                     'desktop/package.json', 'pyproject.toml', 'uv.lock'):
        if not (source / relative).exists():
            raise ValueError(f'Source snapshot is missing {relative}')
    return source


def pytest_summary(text):
    """Counts-only pytest result for the shareable report (no paths)."""
    counts = {}
    for count, label in re.findall(
            r'(\d+) (passed|failed|skipped|deselected|xfailed|xpassed|errors?)\b',
            text or ''):
        counts[label] = int(count)
    if not counts:
        return None
    order = ('passed', 'failed', 'skipped', 'deselected', 'xfailed', 'xpassed',
             'error', 'errors')
    return ', '.join(f'{counts[label]} {label}' for label in order if label in counts)


def acceptance(output_root):
    base = safe_output(output_root, (ROOT / '.tmp_tests',))
    directory = base / f'run-{uuid.uuid4().hex}'
    directory.mkdir(parents=True, exist_ok=False)
    steps = [{'name': name, 'result': 'NOT RUN', 'exit_code': None} for name in STEPS]
    report = {'schema_version': 1, 'kind': f'{TOOL}-release-acceptance', 'ok': False,
              'acceptance_mode': 'committed-clean-head', 'hardware_touched': False,
              'source_commit': None, 'project_version': None,
              'pytest': {'command': 'python ' + ' '.join(FULL_TEST_COMMAND)
                         + ' --basetemp <run>/pytest-no-hardware', 'status': 'NOT RUN'},
              'steps': steps}
    saved = os.environ.copy()
    commands = 0
    requirements = None
    snapshot = None
    def invoke(*args, **kwargs):
        nonlocal commands
        commands += 1
        return run(*args, log=directory / f'command-{commands:03}.txt', **kwargs)
    def clean_head():
        head = invoke('git', 'rev-parse', 'HEAD').strip()
        if invoke('git', 'status', '--porcelain', '--untracked-files=all').strip():
            raise ValueError('Release acceptance requires a clean committed HEAD')
        # Hidden tracked-file changes must not slip past the clean check.
        flags = invoke('git', 'ls-files', '-v').splitlines()
        if any(line[:1] == 'S' or line[:1].islower() for line in flags):
            raise ValueError('Hidden tracked-file changes are not allowed')
        return head
    def execute(name):
        nonlocal requirements, snapshot
        if name == 'git-source':
            report['source_commit'] = clean_head()
        elif name == 'required-tools':
            builders.require_windows_x64()
            builders.require_project_python(ROOT)
            invoke('git', '--version')
            invoke(sys.executable, '-I', '-c', 'import build, PyInstaller, tkinter; tkinter.Tcl()')
            invoke('node', '-e', 'const [a,b]=process.versions.node.split(".").map(Number); if(a<22||(a===22&&b<12))process.exit(1)')
            invoke(*builders.npm_command('--version'))
            invoke('uv', '--version')
            # The actual installed environment, not only the lockfile.
            invoke('uv', 'sync', '--check', '--locked', '--all-extras',
                   '--python', sys.executable)
            invoke('powershell.exe', '-NoProfile', '-Command',
                   '$PSVersionTable.PSVersion.ToString()')
            # The fake-VISA PowerShell tests in the full suite need pwsh;
            # without it they would skip instead of running.
            invoke('pwsh', '--version')
        elif name == 'versions':
            report['project_version'] = version_of()
        elif name == 'tests':
            # Fixed formal gate, exactly once; no earlier result is reused
            # and a failure stops the formal build and handoff.
            report['pytest']['status'] = 'FAIL'
            try:
                output = invoke(sys.executable, *FULL_TEST_COMMAND,
                                '--basetemp', directory / 'pytest-no-hardware',
                                timeout=3600)
            except Exception:
                # Counts only, parsed from the local command log; the raw
                # output itself never enters the shareable report.
                log = directory / f'command-{commands:03}.txt'
                summary = pytest_summary(
                    log.read_text(encoding='utf-8', errors='replace')
                    if log.is_file() else '')
                if summary:
                    report['pytest']['summary'] = summary
                raise
            summary = pytest_summary(output)
            if summary:
                report['pytest']['summary'] = summary
            report['pytest']['status'] = 'PASS'
            for check in NODE_CHECKS:
                invoke('node', *check)
            if clean_head() != report['source_commit']:
                raise ValueError('Git HEAD or working tree changed during tests')
        elif name == 'build-release':
            if clean_head() != report['source_commit']:
                raise ValueError('Git HEAD or working tree changed before build')
            snapshot = create_snapshot(directory, report['source_commit'], invoke)
            if version_of(snapshot) != report['project_version']:
                raise ValueError('Source snapshot version mismatch')
            build(directory / 'release', report['project_version'], invoke,
                  source_root=snapshot, formal=True)
        elif name == 'release-layout':
            smoke_release(directory / 'release' / report['project_version'],
                          report['project_version'],
                          directory / 'Windows smoke 測試', invoke,
                          source_root=snapshot)
            release = directory / 'release' / report['project_version']
            report['artifact_hashes'] = {p.name: digest(p) for p in release.iterdir()}
            requirements = locked_requirements(directory, invoke,
                                               source_root=snapshot)
        elif name in ('wheel-install', 'sdist-install'):
            version = report['project_version']
            path = directory / name
            path.mkdir()
            artifact = names(version)[1 if name == 'wheel-install' else 2]
            installed_smoke(directory / 'release' / version / artifact, path, version,
                            invoke, requirements, source_root=snapshot)
        elif name == 'preflight':
            invoke(*powershell('preflight-cli.ps1'))
            invoke(*powershell('live-cli-check.ps1', *PLAN_ONLY))
        elif name == 'source-unchanged':
            invoke('git', 'diff', '--check')
            if clean_head() != report['source_commit']:
                raise ValueError('Git HEAD changed during acceptance')
            release = directory / 'release' / report['project_version']
            check_files(release, report['project_version'])
            if {p.name: digest(p) for p in release.iterdir()} != report['artifact_hashes']:
                raise ValueError('Release artifacts changed during acceptance')
    try:
        for key in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'UV_PROJECT_ENVIRONMENT',
                    'UV_INTERNAL__PYTHONHOME', 'PYTHONOPTIMIZE', 'PYTEST_ADDOPTS',
                    'PYTEST_PLUGINS', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD',
                    'GIT_DIR', 'GIT_WORK_TREE', 'NODE_OPTIONS'):
            os.environ.pop(key, None)
        os.environ['PYTHONNOUSERSITE'] = '1'
        for step in steps:
            start = time.monotonic()
            try:
                execute(step['name'])
                step.update(result='PASS', exit_code=0)
            except Exception as exc:
                # The shareable report carries no local paths or raw output;
                # details stay in this run's local logs, as in Meters.
                (directory / 'failure.txt').write_text(
                    traceback.format_exc(), encoding='utf-8')
                step.update(result='FAIL', exit_code=getattr(exc, 'returncode', 1) or 1,
                            error=f'{step["name"]} failed ({type(exc).__name__}); '
                                  'see local command logs.')
                raise
            finally:
                step['duration_ms'] = round((time.monotonic() - start) * 1000)
        report['ok'] = True
    finally:
        os.environ.clear()
        os.environ.update(saved)
        (directory / 'report.json').write_text(json.dumps(report, indent=2) + '\n',
                                               encoding='utf-8')
        summary = [f'# {TOOL} Release Acceptance', '',
                   f'Result: {"PASS" if report["ok"] else "FAIL"}',
                   f'Commit: {report["source_commit"]}',
                   f'Version: {report["project_version"]}', 'Hardware touched: false',
                   f'Full no-hardware pytest: {report["pytest"]["status"]}'
                   + (f' ({report["pytest"]["summary"]})'
                      if report['pytest'].get('summary') else ''), '']
        summary.extend(f'- {s["name"]}: {s["result"]}' +
                       (f' — {s["error"]}' if s.get('error') else '') for s in steps)
        if report.get('artifact_hashes'):
            summary.extend(['', 'Artifacts:'] +
                           [f'- {name}: {value}' for name, value in
                            sorted(report['artifact_hashes'].items())])
        (directory / 'summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
        print('Acceptance report written to the local run directory.', flush=True)


def validate_report(report, version, commit):
    """Return the accepted four-file hashes, or refuse the handoff."""
    steps = report.get('steps') if isinstance(report, dict) else None
    if (not isinstance(report, dict)
            or report.get('schema_version') != 1
            or report.get('kind') != f'{TOOL}-release-acceptance'
            or report.get('ok') is not True or report.get('hardware_touched') is not False
            or report.get('acceptance_mode') != 'committed-clean-head'
            or report.get('source_commit') != commit
            or report.get('project_version') != version
            or not isinstance(steps, list)
            or [step.get('name') if isinstance(step, dict) else None for step in steps]
            != list(STEPS)
            or any(step.get('result') != 'PASS' or type(step.get('exit_code')) is not int
                   or step.get('exit_code') != 0 for step in steps)
            or not isinstance(report.get('pytest'), dict)
            or report['pytest'].get('status') != 'PASS'):
        raise ValueError('Acceptance report did not pass for this version and commit')
    hashes = report.get('artifact_hashes')
    if (not isinstance(hashes, dict) or set(hashes) != {*names(version), 'checksums.txt'}
            or any(not isinstance(value, str)
                   or not re.fullmatch(r'[0-9a-f]{64}', value) for value in hashes.values())):
        raise ValueError('Acceptance report has no complete artifact hashes')
    return hashes


def verify_against_report(directory, version, hashes):
    check_files(directory, version)
    if {p.name: digest(p) for p in Path(directory).iterdir()} != hashes:
        raise ValueError('Release artifacts changed after acceptance')


def load_report(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (ValueError, OSError) as exc:
        raise ValueError(f'Invalid acceptance report: {Path(path).name}') from exc


def accepted_directory(output_root, version, commit):
    runs = list(output_root.iterdir())
    if len(runs) != 1 or not runs[0].is_dir() or not runs[0].name.startswith('run-'):
        raise ValueError('Expected exactly one acceptance run')
    report = load_report(runs[0] / 'report.json')
    hashes = validate_report(report, version, commit)
    directory = runs[0] / 'release' / version
    verify_against_report(directory, version, hashes)
    return directory


def verify_downloaded(directory, report_path, version, commit):
    """Draft gate: downloaded assets must match the same run's PASS report.

    A rewritten ``checksums.txt`` cannot substitute for the report, because
    all four files, including ``checksums.txt`` itself, are compared with
    the hashes recorded by that acceptance run.
    """
    report = load_report(report_path)
    hashes = validate_report(report, version, commit)
    verify_against_report(directory, version, hashes)
    return hashes


def stage_accepted(output_root, destination, version, commit):
    """Copy the same run's original four files and re-verify after staging."""
    runs = list(output_root.iterdir())
    if len(runs) != 1 or not runs[0].is_dir() or not runs[0].name.startswith('run-'):
        raise ValueError('Expected exactly one acceptance run')
    report = load_report(runs[0] / 'report.json')
    hashes = validate_report(report, version, commit)
    source = runs[0] / 'release' / version
    verify_against_report(source, version, hashes)
    destination.mkdir(parents=True, exist_ok=False)
    for name in (*names(version), 'checksums.txt'):
        shutil.copyfile(source / name, destination / name)
    verify_against_report(destination, version, hashes)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('bundle', 'desktop', 'build', 'acceptance',
                                         'smoke', 'archive', 'smoke-archive', 'stage',
                                         'verify-assets', 'version'))
    parser.add_argument('--release-root', type=Path, default=Path('release'))
    parser.add_argument('--output-root', type=Path,
                        default=Path('.tmp_tests/release_acceptance'))
    parser.add_argument('--directory', type=Path)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--root-name', default=TOOL)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--commit')
    parser.add_argument('--basic', action='store_true',
                        help='basic packaging smoke for daily CI; never formal acceptance')
    parser.add_argument('--desktop', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.mode == 'version':
            print(version_of())
            return 0
        if args.mode == 'acceptance':
            acceptance(args.output_root)
            return 0
        if args.mode in ('bundle', 'desktop'):
            # Ordinary bundle/Desktop keep the old entry behavior: no
            # cross-distribution version alignment precondition.  That
            # check stays on the release and formal acceptance paths.
            builders.require_windows_x64()
            builders.require_project_python(ROOT)
            if args.mode == 'bundle':
                builders.build_bundle(ROOT)
            else:
                builders.build_desktop(ROOT)
            return 0
        if args.mode in ('archive', 'smoke-archive'):
            version = None
        else:
            version = version_of()
        if args.mode == 'build':
            builders.require_windows_x64()
            builders.require_project_python(ROOT)
            build(args.release_root, version)
        elif args.mode == 'smoke':
            if args.directory is None or args.destination is None:
                parser.error('smoke requires --directory and --destination')
            smoke_release(args.directory, version,
                          safe_output(args.destination, (ROOT / '.tmp_tests',)),
                          basic=args.basic)
        elif args.mode == 'archive':
            if args.directory is None or args.destination is None:
                parser.error('archive requires --directory and --destination')
            archive_directory(args.directory,
                              safe_output(args.destination, (ROOT / '.tmp_tests',)),
                              args.root_name)
        elif args.mode == 'smoke-archive':
            if args.archive is None or args.directory is None or args.destination is None:
                parser.error('smoke-archive requires --archive, --directory and --destination')
            smoke_archive(args.archive, args.directory,
                          safe_output(args.destination, (ROOT / '.tmp_tests',)),
                          args.root_name, desktop=args.desktop)
        elif args.mode == 'verify-assets':
            if args.directory is None:
                parser.error('verify-assets requires --directory')
            if bool(args.report) != bool(args.commit):
                parser.error('verify-assets requires --report and --commit together')
            if args.report:
                verify_downloaded(args.directory, args.report, version, args.commit)
            else:
                check_files(args.directory, version)
        else:  # stage
            if args.destination is None:
                parser.error('stage requires --destination')
            destination = safe_output(args.destination, (ROOT / '.tmp_tests',))
            if args.commit:
                if run('git', 'rev-parse', 'HEAD').strip() != args.commit:
                    raise ValueError('Action commit does not match checkout')
                stage_accepted(safe_output(args.output_root, (ROOT / '.tmp_tests',)),
                               destination, version, args.commit)
            elif args.directory is not None:
                # Ordinary release staging only; this is not a formal handoff.
                check_files(args.directory, version)
                destination.mkdir(parents=True, exist_ok=False)
                for name in (*names(version), 'checksums.txt'):
                    shutil.copyfile(args.directory / name, destination / name)
                check_files(destination, version)
            else:
                parser.error('stage requires --directory or --commit')
    except subprocess.CalledProcessError as exc:
        print(f'Release tooling failed: command exited {exc.returncode}', file=sys.stderr)
        return exc.returncode or 1
    except (ValueError, RuntimeError, OSError) as exc:
        if args.mode == 'acceptance':
            # Formal outer log: exception text may embed local paths or
            # command details; those stay in the local report/logs.
            print('Release tooling failed: see the local acceptance '
                  'report and command logs.', file=sys.stderr)
        else:
            print(f'Release tooling failed: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:
        # Last-resort boundary for damaged inputs and other in-process
        # errors: never leak a traceback, argv or local path to the
        # outer log.  Known parsing boundaries above give the file name;
        # anything unexpected is reported by exception type only.
        if args.mode == 'acceptance':
            print('Release tooling failed: see the local acceptance '
                  'report and command logs.', file=sys.stderr)
        else:
            print(f'Release tooling failed: {type(exc).__name__}',
                  file=sys.stderr)
        return 1
    return 0


def configure_console():
    # Windows redirected streams may use a legacy code page. Keep paths intact
    # for subprocesses and reports, but escape unsupported characters in logs.
    sys.stdout.reconfigure(errors='backslashreplace')
    sys.stderr.reconfigure(errors='backslashreplace')


if __name__ == '__main__':
    configure_console()
    raise SystemExit(main())
