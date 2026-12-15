"""Focused release-gate refusal and archive behavior; real artifacts are smoked separately."""
import importlib.metadata
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
from types import ModuleType
import zipfile

import pytest

from scripts import release_tool as release
from scripts.release_test_evidence import PROFILE

VERSION = '0.1.0'
COMMIT = 'a' * 40
METADATA = (b'Name: electronicload-tool\nVersion: 0.1.0\nRequires-Python: >=3.10\n'
            b'License-Expression: MIT\nLicense-File: LICENSE\n'
            b'License-File: THIRD_PARTY_NOTICES.txt\nRequires-Dist: pyvisa>=1.14\n'
            b'Provides-Extra: webui\nProvides-Extra: all\nProvides-Extra: dev\n'
            b'Requires-Dist: fastapi>=0.115; extra == "webui"\n'
            b'Requires-Dist: fastapi>=0.115; extra == "all"\n'
            b'Requires-Dist: pyinstaller>=6; sys_platform == "win32" and extra == "dev"\n')


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    root.mkdir()
    (root / 'pyproject.toml').write_text('''
[project]
name = "electronicload-tool"
version = "0.1.0"
requires-python = ">=3.10"
license = "MIT"
license-files = ["LICENSE", "THIRD_PARTY_NOTICES.txt"]
dependencies = ["pyvisa>=1.14"]
[project.optional-dependencies]
webui = ["fastapi>=0.115"]
all = ["fastapi>=0.115"]
dev = ["pyinstaller>=6; sys_platform == 'win32'"]
[project.scripts]
electronicload-tool = "electronicload_tool_cli.cli:main"
electronicload-tool-webui = "electronicload_tool_webui.server:main"
electronicload-tool-webui-launcher = "electronicload_tool_webui.launcher:main"
''', encoding='utf-8')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        (root / name).write_bytes(name.encode())
    monkeypatch.setattr(release, 'ROOT', root)
    for owner in ('electronicload_tool_cli/help', 'electronicload_tool_webui/static'):
        path = root / 'src' / owner
        path.mkdir(parents=True)
        (path / 'guide.html').write_bytes(b'guide')
    icon = root / 'desktop/assets/electronicload-icon.ico'
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b'fixture-icon')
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
                 '_internal/electronicload_tool_webui/static/guide.html',
                 *(f'_internal/{name}-{VERSION}.dist-info/METADATA'
                   for name in release.RUNTIME_DISTRIBUTIONS if name != release.DIST)):

        path = desktop / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((root / name).read_bytes() if name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt')
                         else METADATA if name.endswith('METADATA') else
                         b'guide' if name.endswith('guide.html') else b'fixture')
    icon = desktop / '_internal' / release.LAUNCHER_ICON
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes((root / 'desktop/assets/electronicload-icon.ico').read_bytes())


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
              'steps': [{'name': n, 'result': 'PASS', 'exit_code': 0} for n in release.STEPS],
              'artifact_hashes': {p.name: release.digest(p) for p in directory.iterdir()},
              'test_mode': 'Auto',
              'test_evidence': {'commit': COMMIT, 'profile': PROFILE, 'source': 'local',
                                'status': 'passed', 'environment': '1' * 64},
              'runtime_smoke': {'cli': 'PASS', 'worker': 'PASS', 'host': 'PASS'}}
    path = run / 'report.json'
    path.write_text(json.dumps(report), encoding='utf-8')
    return base, directory, path, report


@pytest.mark.parametrize('change', [{'ok': False}, {'hardware_touched': True},
                                   {'source_commit': 'b' * 40}, {'project_version': '1.0.0'},
                                   {'steps': []}, {'artifact_hashes': {}},
                                   {'test_evidence': None}, {'test_mode': 'unknown'},
                                   {'runtime_smoke': {'cli': 'PASS'}}])
def test_acceptance_gate_rejects_mismatched_report(project, change):
    base, directory, path, report = accepted_fixture(project)
    assert release.accepted_directory(base, VERSION, COMMIT)[0] == directory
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
    desktop.mkdir(exist_ok=True)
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
                            env={**os.environ, 'PYTHONIOENCODING': 'cp1252', 'GITHUB_ACTIONS': 'false'},
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert b'\\u6e2c\\u8a66' in result.stdout


@pytest.mark.parametrize('members', [
    ['a', 'A'],
    ['a/file', 'A/other'],
    ['a', 'a/child'],
    ['NUL.txt'],
    ['folder/file.'],
])
def test_zip_refuses_windows_path_conflicts(tmp_path, members):
    archive_path = tmp_path / 'bad.zip'
    root = f'electronicload-tool-{VERSION}'
    with zipfile.ZipFile(archive_path, 'w') as archive:
        for member in members:
            archive.writestr(f'{root}/{member}', b'x')
    with pytest.raises(ValueError):
        release.extract_zip(archive_path, tmp_path / 'out', root)
    assert not (tmp_path / 'out').exists()


def test_dependency_metadata_includes_extra_and_conditional_requirements(project):
    release.check_package_metadata(METADATA, VERSION)
    for bad in (
        METADATA.replace(b'fastapi>=0.115', b'fastapi>=1.0', 1),
        METADATA.replace(b'sys_platform == "win32" and ', b''),
    ):
        with pytest.raises(ValueError, match='dependency metadata'):
            release.check_package_metadata(bad, VERSION)


def test_downloaded_assets_require_original_report_and_selected_mode(project):
    _, directory, path, report = accepted_fixture(project)
    assert release.verify_accepted(directory, path, VERSION, COMMIT, 'Auto') == report['artifact_hashes']
    with pytest.raises(ValueError):
        release.verify_accepted(directory, path, VERSION, COMMIT, 'Full')
    checksum = directory / 'checksums.txt'
    checksum.write_text('\n'.join(reversed(checksum.read_text(encoding='utf-8').splitlines()))
                        + '\n', encoding='utf-8')
    release.check_files(directory, VERSION)
    # A changed checksum file must not pass the original four-hash gate.
    with pytest.raises(ValueError):
        release.verify_accepted(directory, path, VERSION, COMMIT, 'Auto')


def test_fixed_release_uses_one_tracked_snapshot(project):
    desktop = project / 'desktop'
    desktop.mkdir(exist_ok=True)
    (desktop / 'package.json').write_text('{"version":"0.1.0"}', encoding='utf-8')
    (desktop / 'package-lock.json').write_text(
        '{"version":"0.1.0","packages":{"":{"version":"0.1.0"}}}', encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=project, check=True)
    subprocess.run(['git', 'add', '.'], cwd=project, check=True)
    (project / 'not-tracked.txt').write_text('must not enter snapshot', encoding='utf-8')
    sources = []

    def invoke(*args, **kwargs):
        if '--outdir' in args:
            source = Path(args[3])
            assert source != project and not (source / 'not-tracked.txt').exists()
            sources.append(source)
            fake_build(source, Path(args[-1]))
        elif '-SourceRoot' in args:
            sources.append(Path(args[-1]))

    extracted = project / '.tmp_tests/Windows smoke 測試'
    directory = release.build(project / '.tmp_tests/release', VERSION, invoke,
                              fixed_source=True, extracted=extracted)
    assert len(sources) == 2 and sources[0] == sources[1]
    assert not sources[0].exists()
    release.check_layout(extracted / f'electronicload-tool-{VERSION}', VERSION)
    assert len(release.original_hashes(directory, VERSION)) == 4


def test_isolated_install_uses_locked_dependencies_before_artifact(project):
    cwd = project / 'outside'
    work = project / '.tmp_tests/install'
    requirements = project / '.tmp_tests/requirements.txt'
    artifact = project / 'release' / release.names(VERSION)[1]
    calls = []

    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        if args[-1] == '--version':
            return f'{Path(args[0]).stem} {VERSION}'
        if args[-2:] == ('manifest', '--json'):
            return json.dumps({'tool_version': VERSION, 'schema_version': 2,
                               'worker_protocol': {'schema_versions': [3],
                                                   'compatibility_policy': 'v3-only'}})
        return ''

    release.smoke_environment(artifact, work, cwd, VERSION, requirements, invoke)
    installs = [args for args, _ in calls if args[:2] == ('uv', 'pip')]
    assert len(installs) == 2
    assert installs[0][2] == 'sync' and installs[0][-1] == requirements
    assert installs[1][2] == 'install' and '--no-deps' in installs[1]
    assert installs[1][-1] == artifact
    assert all(kwargs['cwd'] == cwd for _, kwargs in calls)


def test_stage_rechecks_copied_files_against_original_report(project, monkeypatch):
    base, _, _, _ = accepted_fixture(project)
    dest = project / '.tmp_tests/stage'
    monkeypatch.setattr(release, 'version_of', lambda: VERSION)
    monkeypatch.setattr(release, 'run', lambda *args, **kwargs: COMMIT)
    monkeypatch.setattr(sys, 'argv', ['release_tool.py', 'stage', '--output-root',
                                    str(base), '--commit', COMMIT, '--test-mode', 'Auto',
                                    '--destination', str(dest)])
    copy = shutil.copyfile

    def tamper(source, destination):
        copy(source, destination)
        if destination.name == release.names(VERSION)[0]:
            destination.write_bytes(b'replaced during copy')

    monkeypatch.setattr(release.shutil, 'copyfile', tamper)
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        release.main()


@pytest.mark.parametrize('host_fails', [False, True])
def test_acceptance_integrates_evidence_and_preserves_runtime_results(project, monkeypatch, host_fails):
    monkeypatch.setattr(release, 'clean_head', lambda *args: COMMIT)
    monkeypatch.setattr(release, 'required_tools', lambda *args: None)
    monkeypatch.setattr(release, 'version_of', lambda *args: VERSION)
    monkeypatch.setattr(release, 'run', lambda *args, **kwargs: '')
    evidence = {'commit': COMMIT, 'profile': PROFILE, 'source': 'local',
                'status': 'passed', 'environment': '1' * 64}
    builds = []
    real_build = release.build

    def select(commit, mode, cache, full, *, actions):
        assert commit == COMMIT and mode == 'Full' and not builds
        return evidence

    def build(root, version, invoke, *, fixed_source, extracted):
        assert fixed_source
        builds.append(root)
        def fake_invoke(*args, **kwargs):
            if '--outdir' in args:
                fake_build(project, Path(args[-1]))
        return real_build(root, version, fake_invoke, extracted=extracted)

    def runtime(target, version, invoke, *, status_path):
        status_path.write_text(json.dumps({
            'cli': 'PASS', 'worker': 'PASS', 'host': 'FAIL' if host_fails else 'PASS',
        }), encoding='utf-8')
        if host_fails:
            raise RuntimeError('fixture Host failure')

    monkeypatch.setattr(release, 'select_evidence', select)
    monkeypatch.setattr(release, 'build', build)
    monkeypatch.setattr(release, 'runtime_smoke', runtime)
    monkeypatch.setattr(release, 'locked_requirements', lambda *args: None)
    monkeypatch.setattr(release, 'installed_smoke', lambda *args: None)
    output = project / '.tmp_tests/acceptance'
    if host_fails:
        with pytest.raises(RuntimeError, match='Host failure'):
            release.acceptance(output, 'Full')
    else:
        release.acceptance(output, 'Full')
    report_path, = output.glob('run-*/report.json')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    assert len(builds) == 1 and report['test_evidence'] == evidence
    assert report['ok'] is not host_fails
    assert report['runtime_smoke'] == {
        'cli': 'PASS', 'worker': 'PASS', 'host': 'FAIL' if host_fails else 'PASS'}
    steps = {item['name']: item['result'] for item in report['steps']}
    assert steps['tests'] == 'PASS'
    if host_fails:
        assert steps['release-layout'] == 'FAIL' and steps['wheel-install'] == 'NOT RUN'
    else:
        assert set(steps.values()) == {'PASS'}
        release.verify_accepted(report_path.parent / 'release' / VERSION, report_path,
                                VERSION, COMMIT, 'Full')


def test_windows_spec_keeps_installed_metadata_and_snapshot_source(project, monkeypatch):
    # The sdist build leaves an egg-info in the tracked-source snapshot.
    # Exercise the real spec with the installed metadata lookup and lightweight
    # stand-ins for PyInstaller's expensive binary Analysis/EXE operations.
    snapshot = project / '.tmp_tests/source'
    snapshot_src = snapshot / 'src'
    shutil.copytree(project / 'src', snapshot_src)
    egg = snapshot_src / 'electronicload_tool.egg-info'
    egg.mkdir()
    (egg / 'PKG-INFO').write_bytes(METADATA)
    venv = project / '.venv'
    site = venv / 'Lib/site-packages'
    installed = site / f'electronicload_tool-{VERSION}.dist-info'
    installed.mkdir(parents=True)
    (installed / 'METADATA').write_bytes(METADATA)
    (venv / 'LICENSE.txt').write_text('Python notice', encoding='utf-8')
    # Include the editable checkout path, as uv sync does.
    monkeypatch.setattr(sys, 'path', [str(site), str(project / 'src')])
    monkeypatch.setattr(sys, 'prefix', str(venv))
    monkeypatch.setattr(sys, 'base_prefix', str(venv))
    metadata_paths = []
    analyses = []

    def copy_metadata(name, recursive=False):
        if name != release.TOOL:
            return []
        dist = importlib.metadata.distribution(name)
        assert dist.read_text('METADATA') is not None
        metadata_paths.append(dist._path)
        return [(str(dist._path), dist._path.name)]

    def analysis(entries, *, pathex, datas, hiddenimports):
        assert str(project / 'src') not in sys.path
        assert str(snapshot_src) in sys.path
        assert pathex == [str(snapshot_src)]
        assert Path(entries[0]).is_relative_to(snapshot)
        assert (str(installed), installed.name) in datas
        analyses.append(datas)
        return type('AnalysisResult', (), {
            'pure': [], 'scripts': [], 'binaries': [], 'datas': datas,
        })()

    for name, members in {
        'PyInstaller.building.api': {'COLLECT': lambda *a, **kw: None,
                                     'EXE': lambda *a, **kw: None,
                                     'PYZ': lambda *a, **kw: None},
        'PyInstaller.building.build_main': {'Analysis': analysis},
        'PyInstaller.utils.hooks': {'copy_metadata': copy_metadata},
    }.items():
        module = ModuleType(name)
        vars(module).update(members)
        monkeypatch.setitem(sys.modules, name, module)
    runpy.run_path(str(Path(__file__).resolve().parents[1] /
                       'scripts/electronicload-tool-windows.spec'),
                   init_globals={'SPECPATH': str(snapshot / 'scripts')})
    assert metadata_paths == [installed]
    assert len(analyses) == 3
    # Product resources are staged by the shared helper, not by Analysis.
    assert all(not any('electronicload_tool_cli/help' in dest
                       or 'electronicload_tool_webui/static' in dest
                       for _, dest in datas) for datas in analyses)


def test_actions_failure_shares_only_known_build_diagnostics(project, monkeypatch, capsys):
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    log = project / 'private.log'
    def fail(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 1, 'Release build stage: desktop-assets\n'
            'Release build stage: PRIVATE-PATH\n',
            'Release artifact failure: Invalid packaged assets: '
            'electronicload_tool_webui/static/help/guide.html (SHA-256 mismatch)\n'
            'PRIVATE TOKEN AND PATH\n')
    monkeypatch.setattr(release.subprocess, 'run', fail)
    with pytest.raises(subprocess.CalledProcessError):
        release.run('powershell.exe', 'build_desktop.ps1', log=log)
    output = capsys.readouterr()
    assert 'Release build stage: desktop-assets' in output.err
    assert 'static/help/guide.html (SHA-256 mismatch)' in output.err
    assert 'PRIVATE' not in output.out + output.err
    assert 'PRIVATE TOKEN AND PATH' in log.read_text(encoding='utf-8')


def test_runtime_assembly_uses_selected_source_bytes_and_checks_final_desktop(project):
    snapshot = project / '.tmp_tests/source with space 測試'
    shutil.copytree(project / 'src', snapshot / 'src')
    shutil.copytree(project / 'desktop', snapshot / 'desktop')
    shutil.copy2(project / 'pyproject.toml', snapshot / 'pyproject.toml')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        shutil.copy2(project / name, snapshot / name)
    desktop_config = snapshot / 'desktop'
    (desktop_config / 'package.json').write_text('{"version":"0.1.0"}', encoding='utf-8')
    (desktop_config / 'package-lock.json').write_text(
        '{"version":"0.1.0","packages":{"":{"version":"0.1.0"}}}', encoding='utf-8')
    nested = snapshot / 'src/electronicload_tool_webui/static/help/webui.zh-TW.html'
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b'snapshot help\r\n')
    (snapshot / 'src/electronicload_tool_cli/help/guide.html').write_bytes(b'snapshot CLI')
    # Model actual fresh PyInstaller and Electron outputs, then exercise the
    # real filesystem assembly without mocking copy or hash functions.
    bundle = snapshot / 'dist/electronicload-tool'
    for name in release.EXES - {'Electronic Load Tool.exe'}:
        (bundle / name).parent.mkdir(parents=True, exist_ok=True)
        (bundle / name).write_bytes(b'exe')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.txt'):
        shutil.copy2(snapshot / name, bundle / name)
    (bundle / '_internal').mkdir()
    (bundle / '_internal/python313.dll').write_bytes(b'dll')
    (bundle / '_internal/.hidden').write_bytes(b'hidden')
    for distribution in release.RUNTIME_DISTRIBUTIONS:
        meta = bundle / '_internal' / f'{distribution}-{VERSION}.dist-info/METADATA'
        meta.parent.mkdir()
        meta.write_bytes(METADATA)
    # Simulate a conflicting earlier package-data collection. The explicit
    # staging step owns these resources and copies the selected source bytes.
    stale = bundle / '_internal/electronicload_tool_cli/help/guide.html'
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b'wrong source')
    release.assemble_runtime(snapshot, 'bundle')
    assert stale.read_bytes() == b'snapshot CLI'
    target = snapshot / 'dist/desktop/win-unpacked'
    for name in ('Electronic Load Tool.exe', 'LICENSE.electron.txt',
                 'LICENSES.chromium.html', 'resources/app.asar'):
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'electron')
    release.assemble_runtime(snapshot, 'desktop')
    assert (target / '_internal/.hidden').read_bytes() == b'hidden'
    asset = target / '_internal/electronicload_tool_webui/static/help/webui.zh-TW.html'
    assert asset.read_bytes() == nested.read_bytes()
    asset.write_bytes(b'changed')
    with pytest.raises(ValueError, match='static/help/webui.zh-TW.html'):
        release.check_layout(target, VERSION, snapshot)
    asset.write_bytes(nested.read_bytes())
    (target / '_internal' / release.LAUNCHER_ICON).unlink()
    with pytest.raises(ValueError, match='Launcher icon'):
        release.check_layout(target, VERSION, snapshot)
