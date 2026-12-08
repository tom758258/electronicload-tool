"""Focused release-gate refusal and archive behavior; real artifacts are smoked separately."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

import pytest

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
