"""Focused release-gate refusal and archive behavior; real artifacts are smoked separately."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import zipfile

import pytest

from scripts import release_builders as builders
from scripts import release_tool as release

VERSION = '0.1.0'
COMMIT = 'a' * 40
METADATA = (b'Name: electronicload-tool\nVersion: 0.1.0\nRequires-Python: >=3.10\n'
            b'License-Expression: MIT\nLicense-File: LICENSE\n'
            b'License-File: THIRD_PARTY_NOTICES.txt\nRequires-Dist: pyvisa>=1.14\n'
            b'Provides-Extra: webui\nProvides-Extra: all\nProvides-Extra: dev\n')


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    root.mkdir()
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        (root / name).write_bytes(name.encode())
    monkeypatch.setattr(release, 'ROOT', root)
    # The fake distribution build also creates the Desktop output; the real
    # Desktop builder is covered by its own tests below.
    monkeypatch.setattr(builders, 'build_desktop',
                        lambda source, invoke=None, **kwargs:
                        Path(source) / 'dist/desktop/win-unpacked')
    for owner in ('electronicload_tool_cli/help', 'electronicload_tool_webui/static'):
        path = root / 'src' / owner
        path.mkdir(parents=True)
        (path / 'guide.html').write_bytes(b'guide')
    return root


def fake_build(root, directory):
    directory.mkdir(parents=True, exist_ok=True)
    _, wheel, sdist = release.names(VERSION)
    with zipfile.ZipFile(directory / wheel, 'w') as archive:
        archive.writestr(f'electronicload_tool-{VERSION}.dist-info/METADATA', METADATA)
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
            archive.writestr(f'electronicload_tool-{VERSION}.dist-info/licenses/{name}',
                             (root / name).read_bytes())
        archive.writestr(f'electronicload_tool-{VERSION}.dist-info/entry_points.txt',
                         '[console_scripts]\n'
                         'electronicload-tool = electronicload_tool_cli.cli:main\n'
                         'electronicload-tool-webui = electronicload_tool_webui.server:main\n'
                         'electronicload-tool-webui-launcher = electronicload_tool_webui.launcher:main\n')
        for package in ('core', 'cli', 'webui'):
            archive.writestr(f'electronicload_tool_{package}/__init__.py', b'')
    with tarfile.open(directory / sdist, 'w:gz') as archive:
        entry = tarfile.TarInfo(f'electronicload_tool-{VERSION}/PKG-INFO')
        entry.size = len(METADATA)
        archive.addfile(entry, io.BytesIO(METADATA))
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
            data = (root / name).read_bytes()
            entry = tarfile.TarInfo(f'electronicload_tool-{VERSION}/{name}')
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    desktop = root / 'dist/desktop/win-unpacked'
    for name in (*release.EXES, 'LICENSE', 'THIRD_PARTY_NOTICES.txt', 'LICENSE.electron.txt',
                 'LICENSES.chromium.html', 'resources/app.asar', '_internal/python313.dll',
                 f'_internal/electronicload_tool-{VERSION}.dist-info/METADATA', '.hidden',
                 '_internal/electronicload_tool_cli/help/guide.html',
                 '_internal/electronicload_tool_webui/static/guide.html'):
        path = desktop / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((root / name).read_bytes() if name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt')
                         else METADATA if name.endswith('METADATA') else
                         b'guide' if name.endswith('guide.html') else b'fixture')


def make_release(root, directory):
    def invoke(*args, **kwargs):
        if '--outdir' in args:
            fake_build(root, Path(args[-1]))
    return release.build(directory, VERSION, invoke)


def test_release_zip_preserves_layout_and_all_files(project):
    directory = make_release(project, project / 'release')
    target = release.extract_zip(directory / release.names(VERSION)[0],
                                 project / '.tmp_tests/extract space',
                                 f'electronicload-tool-{VERSION}')
    release.check_layout(target, VERSION)
    assert release.file_manifest(target) == release.file_manifest(project / 'dist/desktop/win-unpacked')
    assert (target / '.hidden').is_file()
    notice = target / 'THIRD_PARTY_NOTICES.txt'
    assert notice.read_bytes() == (project / notice.name).read_bytes()
    notice.unlink()
    with pytest.raises(ValueError, match='Missing THIRD_PARTY_NOTICES.txt'):
        release.check_layout(target, VERSION)
    notice.write_bytes((project / notice.name).read_bytes())
    assert len(release.check_files(directory, VERSION)) == 3
    release.check_distributions(directory, VERSION)
    with pytest.raises(FileExistsError):
        make_release(project, project / 'release')


@pytest.mark.parametrize('member', ['other/file', 'electronicload-tool-0.1.0/../x',
                                   'electronicload-tool-0.1.0/a\\b',
                                   'electronicload-tool-0.1.0/C:/x'])
def test_zip_rejects_invalid_members(tmp_path, member):
    archive_path = tmp_path / 'bad.zip'
    with zipfile.ZipFile(archive_path, 'w') as archive:
        # zipfile normalizes Windows separators when writing; inject the raw name.
        archive.writestr(member.replace('\\', '/'), b'x')
    if '\\' in member:
        archive_path.write_bytes(archive_path.read_bytes().replace(
            member.replace('\\', '/').encode(), member.encode()))
    with pytest.raises(ValueError):
        release.extract_zip(archive_path, tmp_path / 'out', 'electronicload-tool-0.1.0')
    assert not (tmp_path / 'out').exists()


def test_release_rejects_missing_help_and_duplicate_runtime(project):
    directory = make_release(project, project / 'release')
    target = release.extract_zip(directory / release.names(VERSION)[0],
                                 project / '.tmp_tests/extract', f'electronicload-tool-{VERSION}')
    guide = target / '_internal/electronicload_tool_cli/help/guide.html'
    guide.unlink()
    with pytest.raises(ValueError, match='packaged assets'):
        release.check_layout(target, VERSION)
    guide.write_bytes(b'guide')
    (target / 'resources/backend').mkdir()
    with pytest.raises(ValueError, match='runtime layout'):
        release.check_layout(target, VERSION)


@pytest.mark.parametrize('script', ['build_windows_bundle.ps1', 'build_desktop.ps1',
                                    'build_release.ps1', 'release-acceptance.ps1'])
def test_powershell_entries_reject_unknown_parameters(script):
    # [CmdletBinding()] is what makes an unknown parameter a binding error;
    # without it the argument lands in $args and the build starts anyway.
    text = (release.ROOT / 'scripts' / script).read_text(encoding='utf-8')
    assert text.startswith('[CmdletBinding()]\nparam(')
    powershell = shutil.which('pwsh') or shutil.which('powershell')
    if powershell is None:
        return
    result = subprocess.run(
        [powershell, '-NoProfile', '-File', str(release.ROOT / 'scripts' / script),
         '-UnknownParameterXYZ'],
        capture_output=True, encoding='utf-8', errors='replace', timeout=60)
    assert result.returncode != 0
    assert 'UnknownParameterXYZ' in result.stdout + result.stderr


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'wrong-version'])
def test_layout_rejects_bad_frozen_metadata(project, change):
    directory = make_release(project, project / 'release')
    target = release.extract_zip(directory / release.names(VERSION)[0],
                                 project / '.tmp_tests/extract', f'electronicload-tool-{VERSION}')
    metadata = target / f'_internal/electronicload_tool-{VERSION}.dist-info/METADATA'
    if change == 'missing':
        metadata.unlink()
    elif change == 'duplicate':
        other = target / '_internal/electronicload_tool-9.9.9.dist-info/METADATA'
        other.parent.mkdir(parents=True)
        other.write_bytes(METADATA)
    else:
        metadata.write_bytes(METADATA.replace(b'Version: 0.1.0', b'Version: 0+unknown'))
    with pytest.raises(ValueError):
        release.check_layout(target, VERSION)


def test_output_paths_cannot_escape(project):
    with pytest.raises(ValueError):
        release.safe_output(Path('release/../../outside'), (project / 'release',))
    with pytest.raises(ValueError):
        release.safe_output(Path('src'), (project / 'release', project / '.tmp_tests'))


def test_checksum_refuses_tampered_or_extra_artifacts(project):
    directory = make_release(project, project / 'release')
    extra = directory / 'extra.txt'
    extra.write_text('extra')
    with pytest.raises(ValueError, match='exactly four'):
        release.check_files(directory, VERSION)
    extra.unlink()
    (directory / release.names(VERSION)[0]).write_bytes(b'changed')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        release.check_files(directory, VERSION)


def accepted_fixture(project):
    base = project / '.tmp_tests/acceptance'
    run = base / 'run-test'
    directory = make_release(project, run / 'release')
    report = {'schema_version': 1, 'kind': 'electronicload-tool-release-acceptance',
              'ok': True, 'hardware_touched': False, 'acceptance_mode': 'committed-clean-head',
              'source_commit': COMMIT, 'project_version': VERSION,
              'pytest': {'status': 'PASS'},
              'steps': [{'name': n, 'result': 'PASS', 'exit_code': 0} for n in release.STEPS],
              'artifact_hashes': {p.name: release.digest(p) for p in directory.iterdir()}}
    path = run / 'report.json'
    path.write_text(json.dumps(report), encoding='utf-8')
    return base, directory, path, report


@pytest.mark.parametrize('change', [{'ok': False}, {'hardware_touched': True},
                                   {'source_commit': 'b' * 40}, {'project_version': '1.0.0'},
                                   {'steps': []}, {'artifact_hashes': {}}])
def test_acceptance_gate_rejects_mismatched_report(project, change):
    base, directory, path, report = accepted_fixture(project)
    assert release.accepted_directory(base, VERSION, COMMIT) == directory
    report.update(change)
    path.write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(ValueError):
        release.accepted_directory(base, VERSION, COMMIT)


def test_acceptance_gate_refuses_rehashed_artifact(project):
    base, directory, _, _ = accepted_fixture(project)
    (directory / release.names(VERSION)[0]).write_bytes(b'replaced')
    (directory / 'checksums.txt').write_text(''.join(
        f'{release.digest(directory / name)}  {name}\n' for name in release.names(VERSION)),
        encoding='utf-8')
    with pytest.raises(ValueError, match='changed after acceptance'):
        release.accepted_directory(base, VERSION, COMMIT)


def test_failed_acceptance_retains_report(project, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('git unavailable')
    monkeypatch.setattr(release, 'run', fail)
    base = project / '.tmp_tests/acceptance'
    with pytest.raises(RuntimeError, match='git unavailable'):
        release.acceptance(base)
    path, = base.glob('run-*/report.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    assert report['ok'] is False and report['hardware_touched'] is False
    assert report['steps'][0]['result'] == 'FAIL'
    assert all(s['result'] == 'NOT RUN' for s in report['steps'][1:])
    assert path.with_name('summary.md').is_file()


def test_version_source_requires_python_and_electron_lock_alignment(project):
    (project / 'pyproject.toml').write_text('[project]\nversion = "0.1.0"\n', encoding='utf-8')
    desktop = project / 'desktop'
    desktop.mkdir()
    (desktop / 'package.json').write_text('{"version": "0.1.0"}', encoding='utf-8')
    lock = desktop / 'package-lock.json'
    lock.write_text('{"version": "0.1.0", "packages": {"": {"version": "0.1.0"}}}', encoding='utf-8')
    assert release.version_of() == VERSION
    lock.write_text('{"version": "0.1.0", "packages": {"": {"version": "0.2.0"}}}', encoding='utf-8')
    with pytest.raises(ValueError, match='versions must match'):
        release.version_of()


def test_unicode_command_logging_with_legacy_console():
    code = ('import sys; from scripts import release_tool as r; r.configure_console(); '
            'assert r.run(sys.executable, "-c", "pass", "\\u6e2c\\u8a66") == ""')
    result = subprocess.run([sys.executable, '-c', code], cwd=release.ROOT,
                            env={**os.environ, 'PYTHONIOENCODING': 'cp1252'},
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert b'\\u6e2c\\u8a66' in result.stdout


def builder_source(tmp_path):
    source = tmp_path / 'source'
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    spec = source / 'scripts/electronicload-tool-windows.spec'
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text('# spec', encoding='utf-8')
    notice = source / 'scripts/licenses/tcl-8.6.license.terms'
    notice.parent.mkdir(parents=True, exist_ok=True)
    notice.write_bytes(b'upstream tcl notice\n')
    icon = source / 'desktop/assets/electronicload-icon.ico'
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes(b'icon')
    for owner in ('electronicload_tool_cli/help', 'electronicload_tool_webui/static'):
        path = source / 'src' / owner
        path.mkdir(parents=True)
        (path / 'guide.html').write_bytes(b'guide')
    return source


def fake_builder_invoke(source, calls, *, tcl_version='8.6.15', tcl_notice=None):
    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        if builders.TK_PROBE in args:
            return tcl_version + '\n'
        if '--distpath' in args:
            bundle = source / 'dist/electronicload-tool'
            files = {
                'electronicload-tool.exe': b'cli',
                'electronicload-tool-webui-launcher.exe': b'launcher',
                'electronicload-tool-webui-host.exe': b'host',
                '_internal/python313.dll': b'dll',
                '_internal/_tk_data/license.terms': b'tk notice',
                '_internal/electronicload_tool_cli/help/guide.html': b'guide',
                '_internal/electronicload_tool_webui/static/guide.html': b'guide',
                '_internal/electronicload_tool_webui/assets/electronicload-icon.ico': b'icon',
            }
            if tcl_notice is not None:
                files['_internal/_tcl_data/license.terms'] = tcl_notice
            for distribution in builders.METADATA_DISTRIBUTIONS:
                files[f'_internal/{distribution}-1.dist-info/METADATA'] = b'metadata'
            for name, data in files.items():
                path = bundle / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        if 'dist:win' in args:
            desktop = source / 'dist/desktop/win-unpacked'
            for name in ('Electronic Load Tool.exe', 'resources/app.asar',
                         'LICENSE.electron.txt', 'LICENSES.chromium.html'):
                path = desktop / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'fixture')
        return ''
    return invoke


def test_python_builders_chain_without_powershell(tmp_path, monkeypatch):
    source = builder_source(tmp_path)
    # Even an inherited PYTHONPATH pointing at the snapshot src must not reach
    # PyInstaller: the wheel/sdist build leaves a *.egg-info there that would
    # shadow the installed dist-info in copy_metadata.
    monkeypatch.setenv('PYTHONPATH', str(source / 'src'))
    monkeypatch.setattr(builders, 'npm_command', lambda *args: ('npm', *args))
    calls = []
    desktop = builders.build_desktop(
        source, fake_builder_invoke(source, calls), require_windows=False)
    assert desktop == source / 'dist/desktop/win-unpacked'
    commands = [args for args, _ in calls]
    assert not any('powershell' in str(arg).lower() for args in commands for arg in args)
    pyinstaller = next(args for args in commands if '--distpath' in args)
    assert str(source / 'scripts/electronicload-tool-windows.spec') in map(str, pyinstaller)
    env = next(kwargs['env'] for args, kwargs in calls if '--distpath' in args)
    assert 'PYTHONPATH' not in env
    assert env['PYTHONNOUSERSITE'] == '1'
    # --clean must only clear this source tree's dedicated PyInstaller
    # cache, never the shared per-user cache.
    assert env['PYINSTALLER_CONFIG_DIR'] == str(source / 'build/pyinstaller-config')
    npm = [args[1:] for args in commands if args[0] == 'npm']
    assert npm == [('ci',), ('run', 'check'), ('run', 'dist:win')]
    assert (desktop / '_internal/_tcl_data/license.terms').read_bytes() == b'upstream tcl notice\n'
    assert (desktop / 'LICENSE').read_bytes() == b'LICENSE'


@pytest.mark.parametrize('version,notice,match', [
    ('8.6.15', b'different notice', 'differs from upstream'),
    ('8.7.0', None, 'Missing upstream Tcl license'),
])
def test_bundle_tcl_notice_rules(tmp_path, version, notice, match):
    source = builder_source(tmp_path)
    with pytest.raises(ValueError, match=match):
        builders.build_bundle(
            source, fake_builder_invoke(source, [], tcl_version=version, tcl_notice=notice),
            require_windows=False)


def test_remove_owned_refuses_linked_ancestor_and_target(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    external = tmp_path / 'external'
    external.mkdir()
    sentinel = external / 'keep.txt'
    sentinel.write_text('keep', encoding='utf-8')
    source.mkdir()
    (source / 'dist').mkdir()
    # Portable refusal contract: even where the account cannot create a
    # symlink or junction, the linked-ancestor check itself is exercised
    # here, so the formal suite never skips this boundary.
    monkeypatch.setattr(builders, 'linked',
                        lambda path: Path(path).name == 'dist')
    with pytest.raises(ValueError, match='through a link'):
        builders.safe_remove_owned(source / 'dist/electronicload-tool', source)
    assert sentinel.read_text(encoding='utf-8') == 'keep'
    assert (source / 'dist').is_dir()
    with pytest.raises(ValueError, match='through a link'):
        builders.safe_remove_owned(source / 'dist', source)
    assert sentinel.read_text(encoding='utf-8') == 'keep'
    monkeypatch.undo()
    # Real link where the platform allows it: symlink, or a Windows
    # junction (which needs no special privilege) as the fallback.
    shutil.rmtree(source / 'dist')
    try:
        (source / 'dist').symlink_to(external, target_is_directory=True)
    except OSError:
        if os.name != 'nt':
            return
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(source / 'dist'),
                        str(external)], check=True, capture_output=True)
    with pytest.raises(ValueError, match='through a link'):
        builders.safe_remove_owned(source / 'dist/electronicload-tool', source)
    assert sentinel.read_text(encoding='utf-8') == 'keep'
    with pytest.raises(ValueError, match='through a link'):
        builders.safe_remove_owned(source / 'dist', source)
    assert sentinel.read_text(encoding='utf-8') == 'keep'


def test_bundle_refuses_linked_work_ancestor_and_child(tmp_path, monkeypatch):
    # PyInstaller --clean must never run when its work path (or the child
    # directory it adds itself) could redirect deletion outside the source.
    source = builder_source(tmp_path)
    external = tmp_path / 'external'
    external.mkdir()
    sentinel = external / 'keep.txt'
    sentinel.write_text('keep', encoding='utf-8')
    work = source / 'build/pyinstaller-windows'
    work.mkdir(parents=True)
    (work / 'linked-child').mkdir()
    calls = []
    monkeypatch.setattr(builders, 'linked',
                        lambda path: Path(path).name in ('build', 'linked-child'))
    with pytest.raises(ValueError, match='through a link|linked build output'):
        builders.build_bundle(source, fake_builder_invoke(source, calls),
                              require_windows=False)
    assert not any('--clean' in args for args, _ in calls)
    assert sentinel.read_text(encoding='utf-8') == 'keep'
    monkeypatch.undo()
    # Real linked build ancestor where the platform allows it.
    shutil.rmtree(source / 'build')
    try:
        (source / 'build').symlink_to(external, target_is_directory=True)
    except OSError:
        if os.name != 'nt':
            return
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(source / 'build'),
                        str(external)], check=True, capture_output=True)
    calls.clear()
    with pytest.raises(ValueError, match='through a link'):
        builders.build_bundle(source, fake_builder_invoke(source, calls),
                              require_windows=False)
    assert not any('--clean' in args for args, _ in calls)
    assert sentinel.read_text(encoding='utf-8') == 'keep'


def test_formal_timeout_and_builder_progress_hide_paths(tmp_path, capsys,
                                                        monkeypatch):
    log = tmp_path / 'command-001.txt'
    with pytest.raises(RuntimeError) as caught:
        release.run(sys.executable, '-c', 'import time; time.sleep(5)',
                    '--private-argument', str(tmp_path), log=log, timeout=0.2)
    captured = capsys.readouterr()
    outer = captured.out + captured.err + str(caught.value)
    assert 'private-argument' not in outer
    assert str(tmp_path) not in outer
    assert 'command-001.txt' in outer
    # Formal builder progress carries no absolute output path; ordinary
    # progress keeps showing where the bundle was built.
    source = builder_source(tmp_path / 'formal')
    builders.build_bundle(source, fake_builder_invoke(source, []),
                          require_windows=False, formal=True)
    captured = capsys.readouterr()
    assert str(source) not in captured.out + captured.err
    assert 'Windows onedir bundle built.' in captured.out
    monkeypatch.setattr(release, 'acceptance',
                        lambda root: (_ for _ in ()).throw(
                            RuntimeError(f'failed under {tmp_path}')))
    assert release.main(['acceptance']) == 1
    captured = capsys.readouterr()
    assert str(tmp_path) not in captured.out + captured.err


def acceptance_fixture(project, monkeypatch, *, fail_pytest=False):
    (project / 'pyproject.toml').write_text('[project]\nversion = "0.1.0"\n', encoding='utf-8')
    desktop = project / 'desktop'
    desktop.mkdir(exist_ok=True)
    (desktop / 'package.json').write_text('{"version": "0.1.0"}', encoding='utf-8')
    (desktop / 'package-lock.json').write_text(
        '{"version": "0.1.0", "packages": {"": {"version": "0.1.0"}}}', encoding='utf-8')
    monkeypatch.setattr(builders, 'require_windows_x64', lambda: None)
    monkeypatch.setattr(builders, 'require_project_python', lambda root=None: None)
    monkeypatch.setattr(builders, 'npm_command', lambda *args: ('npm', *args))
    snapshot = project / 'snapshot'
    (snapshot / 'desktop').mkdir(parents=True)
    for relative in ('pyproject.toml', 'desktop/package.json',
                     'desktop/package-lock.json'):
        (snapshot / relative).write_bytes((project / relative).read_bytes())
    monkeypatch.setattr(release, 'create_snapshot',
                        lambda directory, commit, invoke: snapshot)
    built = []
    def fake_build(release_root, version, invoke, source_root=None, *, formal=False):
        assert formal is True
        built.append(source_root)
        directory = Path(release_root) / version
        directory.mkdir(parents=True)
        for name in release.names(version):
            (directory / name).write_bytes(name.encode())
        (directory / 'checksums.txt').write_text(''.join(
            f'{release.digest(directory / name)}  {name}\n'
            for name in release.names(version)), encoding='utf-8')
        return directory
    monkeypatch.setattr(release, 'build', fake_build)
    monkeypatch.setattr(release, 'smoke_release', lambda *args, **kwargs: None)
    monkeypatch.setattr(release, 'locked_requirements',
                        lambda directory, invoke, **kwargs: (directory / 'r.txt', directory / 'b.txt'))
    monkeypatch.setattr(release, 'installed_smoke', lambda *args, **kwargs: None)
    calls = []
    def fake_run(*args, **kwargs):
        calls.append(args)
        if 'pytest' in args and fail_pytest:
            raise subprocess.CalledProcessError(3, [str(arg) for arg in args])
        if args[:3] == ('git', 'rev-parse', 'HEAD'):
            return COMMIT + '\n'
        if args[:2] == ('git', 'ls-files'):
            return 'H file\n'
        if 'pytest' in args:
            return '2544 passed, 3 skipped, 9 deselected in 900.00s\n'
        return ''
    monkeypatch.setattr(release, 'run', fake_run)
    return calls, built


def test_formal_acceptance_runs_full_suite_once_then_builds(project, monkeypatch):
    calls, built = acceptance_fixture(project, monkeypatch)
    release.acceptance(project / '.tmp_tests/acceptance')
    pytest_calls = [args for args in calls if 'pytest' in args]
    assert len(pytest_calls) == 1
    assert pytest_calls[0][1:1 + len(release.FULL_TEST_COMMAND)] == release.FULL_TEST_COMMAND
    assert '--basetemp' in pytest_calls[0]
    node = [args[1:] for args in calls if args[0] == 'node' and len(args) > 1
            and str(args[1]).endswith(('.mjs', '.cjs')) or '--test' in args]
    assert ('tests/webui/test_frontend.mjs',) in node
    assert ('--test', 'tests/webui/desktop-main.test.cjs') in node
    assert any(args[:4] == ('uv', 'sync', '--check', '--locked') for args in calls)
    # Meters Golden Standard boundary: artifacts build from the snapshot,
    # but the validation scripts run from the clean checkout, where their
    # .venv lookup works; the snapshot has no .venv.
    assert len(built) == 1 and built[0] != project
    preflight = next(args for args in calls if 'preflight-cli.ps1' in str(args))
    assert Path(preflight[-1]) == project / 'scripts/preflight-cli.ps1'
    plan = next(args for args in calls if 'live-cli-check.ps1' in str(args))
    assert Path(plan[5]) == project / 'scripts/live-cli-check.ps1'
    assert plan[-len(release.PLAN_ONLY):] == release.PLAN_ONLY
    path, = (project / '.tmp_tests/acceptance').glob('run-*/report.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    assert report['ok'] is True and report['pytest']['status'] == 'PASS'
    assert report['pytest']['summary'] == '2544 passed, 3 skipped, 9 deselected'
    assert [step['result'] for step in report['steps']] == ['PASS'] * len(release.STEPS)
    assert set(report['artifact_hashes']) == {*release.names(VERSION), 'checksums.txt'}


def test_formal_acceptance_pytest_failure_stops_build(project, monkeypatch):
    calls, built = acceptance_fixture(project, monkeypatch, fail_pytest=True)
    with pytest.raises(subprocess.CalledProcessError):
        release.acceptance(project / '.tmp_tests/acceptance')
    assert built == []
    assert not any(str(args[0]) == 'node' and '--test' in args for args in calls)
    path, = (project / '.tmp_tests/acceptance').glob('run-*/report.json')
    report = json.loads(path.read_text(encoding='utf-8'))
    results = {step['name']: step['result'] for step in report['steps']}
    assert results['tests'] == 'FAIL'
    assert all(results[name] == 'NOT RUN' for name in release.STEPS[4:])
    assert report['pytest']['status'] == 'FAIL' and report['ok'] is False
    assert str(project) not in path.read_text(encoding='utf-8')


def test_locked_install_never_reresolves(tmp_path):
    for artifact, backend_expected in (('electronicload_tool-0.1.0-py3-none-any.whl', False),
                                       ('electronicload_tool-0.1.0.tar.gz', True)):
        calls = []
        def invoke(*args, **kwargs):
            calls.append(args)
            if 'manifest' in args:
                return json.dumps({'tool_version': VERSION, 'schema_version': 2,
                                   'worker_protocol': {'schema_versions': [3],
                                                       'compatibility_policy': 'v3-only'}})
            if '--version' in args:
                return f"{Path(args[0]).stem} {VERSION}\n"
            return ''
        directory = tmp_path / artifact
        directory.mkdir()
        requirements = (tmp_path / 'requirements.txt', tmp_path / 'backend.txt')
        release.smoke_environment(Path(artifact), directory, tmp_path, VERSION, invoke,
                                  requirements)
        sync = next(args for args in calls if args[:3] == ('uv', 'pip', 'sync'))
        assert '--require-hashes' in sync
        assert any(str(arg).endswith('requirements.txt') for arg in sync)
        installs = [args for args in calls if args[:3] == ('uv', 'pip', 'install')]
        artifact_install = installs[-1]
        assert '--no-deps' in artifact_install and any(str(arg).endswith(artifact) for arg in artifact_install)
        assert not any('[webui]' in str(arg) for args in calls for arg in args)
        if backend_expected:
            assert '--no-build-isolation' in artifact_install
            assert any(any(str(arg).endswith('backend.txt') for arg in args) and '-r' in args and '--require-hashes' in args
                       for args in installs[:-1])
        else:
            assert '--no-build-isolation' not in artifact_install
            assert len(installs) == 1


def test_setuptools_requirement_extraction():
    exported = ('other==1 \\\n    --hash=sha256:' + 'a' * 64 + '\n'
                "setuptools==84.2.1 ; sys_platform == 'win32' \\\n"
                '    --hash=sha256:' + 'b' * 64 + ' \\\n'
                '    --hash=sha256:' + 'c' * 64 + '\n    # via pyinstaller\n')
    stanza = release.setuptools_requirement(exported)
    assert stanza.startswith('setuptools==84.2.1 \\\n')
    assert 'sys_platform' not in stanza and stanza.count('--hash=sha256:') == 2
    with pytest.raises(ValueError, match='not found'):
        release.setuptools_requirement('other==1\n')


def test_downloaded_and_staged_assets_must_match_same_run_report(project):
    base, directory, report_path, _ = accepted_fixture(project)
    downloaded = project / '.tmp_tests/downloaded'
    downloaded.mkdir(parents=True)
    for path in directory.iterdir():
        (downloaded / path.name).write_bytes(path.read_bytes())
    release.verify_downloaded(downloaded, report_path, VERSION, COMMIT)
    staged = project / '.tmp_tests/staged'
    release.stage_accepted(base, staged, VERSION, COMMIT)
    assert {p.name: release.digest(p) for p in staged.iterdir()} == \
        {p.name: release.digest(p) for p in directory.iterdir()}
    # Rewriting the artifact and its checksums cannot replace the report.
    (downloaded / release.names(VERSION)[0]).write_bytes(b'replaced')
    (downloaded / 'checksums.txt').write_text(''.join(
        f'{release.digest(downloaded / name)}  {name}\n' for name in release.names(VERSION)),
        encoding='utf-8')
    with pytest.raises(ValueError, match='changed after acceptance'):
        release.verify_downloaded(downloaded, report_path, VERSION, COMMIT)
    # Changing only checksums.txt is also refused.
    for path in directory.iterdir():
        (downloaded / path.name).write_bytes(path.read_bytes())
    (downloaded / 'checksums.txt').write_bytes(
        (downloaded / 'checksums.txt').read_bytes() + b'\n')
    with pytest.raises(ValueError):
        release.verify_downloaded(downloaded, report_path, VERSION, COMMIT)
    # A second run makes the handoff ambiguous.
    (base / 'run-second').mkdir()
    with pytest.raises(ValueError, match='exactly one'):
        release.accepted_directory(base, VERSION, COMMIT)


def test_basic_smoke_is_not_the_deep_formal_smoke(project):
    directory = make_release(project, project / 'release')
    for basic in (True, False):
        calls = []
        def invoke(*args, **kwargs):
            calls.append(args)
            return f'electronicload-tool {VERSION}\n' if '--version' in args else ''
        release.smoke_release(directory, VERSION,
                              project / f'.tmp_tests/smoke-{basic}', invoke, basic=basic)
        deep = any('desktop_bundle_smoke.py' in str(args) for args in calls)
        assert deep is not basic
        assert any('webui-launcher' in str(args[0]) and '--version' in args for args in calls)
        if basic:
            assert any('--help' in args for args in calls)


def test_archive_round_trip_and_source_comparison(tmp_path):
    source = tmp_path / 'bundle'
    (source / '_internal').mkdir(parents=True)
    (source / 'electronicload-tool.exe').write_bytes(b'cli')
    (source / '_internal/data.txt').write_bytes(b'data')
    archive = release.archive_directory(source, tmp_path / 'out/bundle.zip', 'electronicload-tool')
    calls = []
    target = release.smoke_archive(archive, source, tmp_path / 'extract',
                                   'electronicload-tool',
                                   lambda *args, **kwargs: calls.append(args) or '')
    assert (target / '_internal/data.txt').read_bytes() == b'data'
    assert any('desktop_bundle_smoke.py' in str(args) for args in calls)
    (source / '_internal/data.txt').write_bytes(b'changed')
    with pytest.raises(ValueError, match='differ'):
        release.smoke_archive(archive, source, tmp_path / 'extract-2',
                              'electronicload-tool', lambda *args, **kwargs: '')


def test_snapshot_extraction_rejects_escaping_members(tmp_path):
    archive_path = tmp_path / 'bad.tar'
    with tarfile.open(archive_path, 'w') as archive:
        entry = tarfile.TarInfo('../outside.txt')
        entry.size = 1
        archive.addfile(entry, io.BytesIO(b'x'))
    with pytest.raises(ValueError, match='Invalid source snapshot'):
        release.extract_snapshot(archive_path, tmp_path / 'source')
    assert not (tmp_path / 'outside.txt').exists()


def test_daily_ci_and_draft_workflow_boundaries():
    tests = (release.ROOT / '.github/workflows/tests.yml').read_text(encoding='utf-8')
    job = tests[tests.index('  windows-release-acceptance:'):]
    assert 'build_release.ps1' in job and 'smoke --basic' in job
    assert 'release-acceptance.ps1' not in job
    assert tests.count("'scripts/release_builders.py'") == 3
    build = (release.ROOT / '.github/workflows/build-windows.yml').read_text(encoding='utf-8')
    draft = build[build.index('  draft-release:'):]
    assert 'download-artifact' in draft and '-evidence' in draft
    assert 'verify-assets' in draft and '--report' in draft and '--commit' in draft
    assert 'command-*.txt' not in build


def test_formal_run_log_keeps_raw_output_local(tmp_path, capsys):
    log = tmp_path / 'command-001.txt'
    code = ("import sys; print('raw-out C:/private/place'); "
            "print('raw-err secret-detail', file=sys.stderr); sys.exit(3)")
    with pytest.raises(subprocess.CalledProcessError):
        release.run(sys.executable, '-c', code, log=log)
    captured = capsys.readouterr()
    assert 'raw-out' not in captured.out + captured.err
    assert 'raw-err' not in captured.out + captured.err
    assert 'private' not in captured.out + captured.err
    assert 'command-001.txt' in captured.err
    saved = log.read_text(encoding='utf-8')
    assert 'raw-out C:/private/place' in saved and 'raw-err secret-detail' in saved
    # Ordinary mode without a log keeps showing the raw output.
    with pytest.raises(subprocess.CalledProcessError):
        release.run(sys.executable, '-c', code)
    captured = capsys.readouterr()
    assert 'raw-err secret-detail' in captured.err


def test_pytest_summary_counts_only():
    assert release.pytest_summary(
        'FAILED tests/x.py::y - boom\n2 failed, 10 passed, 1 skipped in 3s\n'
    ) == '10 passed, 2 failed, 1 skipped'
    assert release.pytest_summary('no counts here') is None
    assert release.pytest_summary('') is None


def test_ordinary_bundle_desktop_skip_version_alignment(project, monkeypatch):
    (project / 'pyproject.toml').write_text('[project]\nversion = "0.1.0"\n',
                                            encoding='utf-8')
    desktop = project / 'desktop'
    desktop.mkdir()
    (desktop / 'package.json').write_text('{"version": "0.2.0"}', encoding='utf-8')
    (desktop / 'package-lock.json').write_text(
        '{"version": "0.2.0", "packages": {"": {"version": "0.2.0"}}}',
        encoding='utf-8')
    monkeypatch.setattr(builders, 'require_windows_x64', lambda: None)
    monkeypatch.setattr(builders, 'require_project_python', lambda root=None: None)
    built = []
    monkeypatch.setattr(builders, 'build_bundle', lambda root: built.append('bundle'))
    monkeypatch.setattr(builders, 'build_desktop', lambda root: built.append('desktop'))
    assert release.main(['bundle']) == 0
    assert release.main(['desktop']) == 0
    assert built == ['bundle', 'desktop']
    # The release path keeps the alignment check and refuses before building.
    assert release.main(['build']) == 1
    assert built == ['bundle', 'desktop']


def test_spec_collects_assets_from_its_own_source_tree(tmp_path, monkeypatch):
    # The spec in a snapshot must collect Help/static from that snapshot,
    # not through the editable install pointing at the original checkout.
    snapshot = tmp_path / 'snapshot'
    for relative, data in (
            ('src/electronicload_tool_cli/help/guide.html', b'cli'),
            ('src/electronicload_tool_webui/static/app.js', b'app'),
            ('src/electronicload_tool_webui/static/help/webui.html', b'web')):
        path = snapshot / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (snapshot / 'desktop/assets').mkdir(parents=True)
    spec = snapshot / 'scripts/electronicload-tool-windows.spec'
    spec.parent.mkdir(parents=True)
    spec.write_bytes((release.ROOT / 'scripts/electronicload-tool-windows.spec')
                     .read_bytes())
    (tmp_path / 'LICENSE.txt').write_text('python license', encoding='utf-8')
    monkeypatch.setattr(sys, 'base_prefix', str(tmp_path))
    captured = {}

    class FakeAnalysis:
        def __init__(self, scripts, pathex=None, datas=None, hiddenimports=None):
            captured.setdefault('datas', []).extend(datas or [])
            captured['pathex'] = pathex
            self.pure = self.scripts = self.binaries = self.datas = []

    import types
    modules = {}
    for name in ('PyInstaller', 'PyInstaller.building', 'PyInstaller.building.api',
                 'PyInstaller.building.build_main', 'PyInstaller.utils',
                 'PyInstaller.utils.hooks'):
        modules[name] = types.ModuleType(name)
    modules['PyInstaller.building.api'].COLLECT = lambda *a, **k: None
    modules['PyInstaller.building.api'].EXE = lambda *a, **k: None
    modules['PyInstaller.building.api'].PYZ = lambda *a, **k: None
    modules['PyInstaller.building.build_main'].Analysis = FakeAnalysis
    modules['PyInstaller.utils.hooks'].copy_metadata = lambda *a, **k: []
    saved = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)
    try:
        code = compile(spec.read_text(encoding='utf-8'), str(spec), 'exec')
        exec(code, {'__name__': 'spec_under_test', 'SPECPATH': str(spec.parent)})
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    sources = {Path(source) for source, _ in captured['datas']
               if 'electronicload_tool_' in str(source)}
    assert sources == {snapshot / 'src/electronicload_tool_cli/help/guide.html',
                       snapshot / 'src/electronicload_tool_webui/static/app.js',
                       snapshot / 'src/electronicload_tool_webui/static/help/webui.html'}
    assert captured['pathex'] == [str(snapshot / 'src')]


def test_formal_smoke_compares_against_snapshot(project, tmp_path):
    directory = make_release(project, project / 'release')
    snapshot = tmp_path / 'snapshot'
    shutil.copytree(project / 'src', snapshot / 'src')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        (snapshot / name).write_bytes((project / name).read_bytes())
    # The original checkout diverges after the snapshot (ignored or edited
    # files); formal smoke must still compare against the snapshot.
    (project / 'src/electronicload_tool_webui/static/guide.html').write_bytes(b'other')
    (project / 'LICENSE').write_bytes(b'changed')
    calls = []

    def invoke(*args, **kwargs):
        calls.append(args)
        return f'electronicload-tool {VERSION}\n' if '--version' in args else ''

    release.smoke_release(directory, VERSION, project / '.tmp_tests/smoke-snapshot',
                          invoke, source_root=snapshot)
    deep = next(args for args in calls if 'desktop_bundle_smoke.py' in str(args))
    assert str(snapshot / 'scripts/desktop_bundle_smoke.py') in map(str, deep)
    with pytest.raises(ValueError):
        release.smoke_release(directory, VERSION,
                              project / '.tmp_tests/smoke-checkout', invoke)


def test_snapshot_extraction_keeps_modes_without_warning(tmp_path):
    import stat
    import warnings
    archive_path = tmp_path / 'source.tar'
    with tarfile.open(archive_path, 'w') as archive:
        entry = tarfile.TarInfo('tool.sh')
        entry.size = 3
        entry.mode = 0o755
        archive.addfile(entry, io.BytesIO(b'#!/bin/sh\n'[:3]))
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        release.extract_snapshot(archive_path, tmp_path / 'source')
    mode = (tmp_path / 'source/tool.sh').stat().st_mode
    if os.name != 'nt':
        assert mode & stat.S_IXUSR


def test_snapshot_extraction_on_python_without_tar_filter(tmp_path, monkeypatch):
    # Older supported Python patch releases reject the filter keyword
    # (and emit no deprecation warning without it).  Simulate that API
    # surface: passing filter would raise TypeError here.
    import warnings
    original = tarfile.TarFile.extractall

    def old_extractall(self, path='.', members=None, *, numeric_owner=False):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            return original(self, path, members,
                            numeric_owner=numeric_owner)

    monkeypatch.setattr(tarfile.TarFile, 'extractall', old_extractall)
    archive_path = tmp_path / 'source.tar'
    with tarfile.open(archive_path, 'w') as archive:
        entry = tarfile.TarInfo('tool.sh')
        entry.size = 3
        entry.mode = 0o755
        archive.addfile(entry, io.BytesIO(b'#!/bin/sh\n'[:3]))
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        release.extract_snapshot(archive_path, tmp_path / 'source')
    assert (tmp_path / 'source/tool.sh').read_bytes() == b'#!/'
    if os.name != 'nt':
        assert (tmp_path / 'source/tool.sh').stat().st_mode & 0o100


def test_damaged_artifacts_and_report_fail_cleanly(project, tmp_path, capsys):
    directory = make_release(project, project / 'release')
    _, wheel, sdist = release.names(VERSION)
    for name in (wheel, sdist):
        original = (directory / name).read_bytes()
        (directory / name).write_bytes(b'not an archive')
        with pytest.raises(ValueError, match='Invalid distribution artifact'):
            release.check_distributions(directory, VERSION)
        (directory / name).write_bytes(original)
    # Damaged ZIP extraction and damaged report JSON take the same clean
    # path: exit 1 through the CLI, file name only, no traceback or path.
    bad_zip = tmp_path / 'broken.zip'
    bad_zip.write_bytes(b'not a zip')
    with pytest.raises(ValueError, match='Invalid ZIP archive: broken.zip'):
        release.extract_zip(bad_zip, tmp_path / 'out', 'electronicload-tool-0.1.0')
    (project / 'pyproject.toml').write_text(
        '[project]\nversion = "0.1.0"\n', encoding='utf-8')
    (project / 'desktop').mkdir(exist_ok=True)
    (project / 'desktop/package.json').write_text(
        '{"version": "0.1.0"}', encoding='utf-8')
    (project / 'desktop/package-lock.json').write_text(
        '{"version": "0.1.0", "packages": {"": {"version": "0.1.0"}}}',
        encoding='utf-8')
    report = tmp_path / 'report.json'
    report.write_text('{not json', encoding='utf-8')
    assert release.main(['verify-assets', '--directory', str(directory),
                         '--report', str(report), '--commit', COMMIT]) == 1
    captured = capsys.readouterr()
    assert 'report.json' in captured.err
    assert 'Traceback' not in captured.err
    assert str(tmp_path) not in captured.err
    # A structurally wrong report (pytest not an object) is refused, not
    # crashed on.
    with pytest.raises(ValueError, match='did not pass'):
        release.validate_report({'pytest': []}, VERSION, COMMIT)
