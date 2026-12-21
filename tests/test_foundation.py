"""Public CLI behavior without hardware access."""

from importlib.metadata import version

import pytest

from electronicload_tool_cli.cli import main


def test_help(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])

    assert exc.value.code == 0
    output = capsys.readouterr()
    assert "--help" in output.out
    assert "--version" in output.out
    assert output.err == ""


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])

    assert exc.value.code == 0
    output = capsys.readouterr()
    assert output.out.strip() == f"electronicload-tool {version('electronicload-tool')}"
    assert output.err == ""


def test_unknown_argument(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--unsupported"])

    assert exc.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "--unsupported" in output.err


def _run_cli(arguments, *, close_stdout=False, close_stderr=False, unbuffered=False):
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = str(root / 'src') + os.pathsep + str(root)
    closers = []

    def endpoint(close):
        if not close:
            return subprocess.PIPE
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        closers.append(write_fd)
        return write_fd

    process = subprocess.Popen(
        [sys.executable, *(['-u'] if unbuffered else []), '-c',
         'from electronicload_tool_cli.cli import main; raise SystemExit(main())',
         *arguments],
        cwd=root, env=env, stdout=endpoint(close_stdout),
        stderr=endpoint(close_stderr))
    for fd in closers:
        os.close(fd)
    try:
        stdout, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    return process.returncode, stdout or b'', stderr or b''


@pytest.mark.parametrize('arguments', [
    ['--help'],
    ['--version'],
    ['manifest'],
    ['capabilities'],
    ['capabilities', '--json'],
    ['measure', '--simulate', '--json'],
    ['measure', '--simulate'],
    ['measure-log', '--simulate', '--interval-s', '0.001', '--count', '10'],
])
def test_cli_stdout_pipe_closed_exits_3_without_traceback(arguments):
    code, _, stderr = _run_cli(arguments, close_stdout=True)
    assert code == 3
    assert b'Traceback' not in stderr
    assert b'stdout output failed' in stderr


def test_cli_stdout_descriptor_closed_at_startup_exits_3():
    import os
    import subprocess
    import sys
    from pathlib import Path

    if os.name != 'posix':
        pytest.skip('closed descriptor startup is POSIX-specific')
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = str(root / 'src') + os.pathsep + str(root)
    process = subprocess.run(
        [sys.executable, '-c',
         'from electronicload_tool_cli.cli import main; raise SystemExit(main())',
         'manifest'],
        cwd=root, env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, timeout=15,
        preexec_fn=lambda: os.close(1))
    assert process.returncode == 3
    assert b'Traceback' not in process.stderr
    assert b'stdout output failed' in process.stderr


@pytest.mark.parametrize('arguments', [['--help'], ['--version'], []])
def test_cli_unbuffered_help_version_stdout_pipe_closed_exits_3(arguments):
    # argparse swallows OSError from unbuffered help/version writes; the
    # CLI boundary must still report the delivery failure as exit 3.
    code, _, stderr = _run_cli(arguments, close_stdout=True, unbuffered=True)
    assert code == 3
    assert b'Traceback' not in stderr
    assert b'stdout output failed' in stderr


def test_cli_workflow_text_stdout_descriptor_closed_at_startup():
    import os
    import subprocess
    import sys
    from pathlib import Path

    if os.name != 'posix':
        pytest.skip('closed descriptor startup is POSIX-specific')
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = str(root / 'src') + os.pathsep + str(root)
    process = subprocess.run(
        [sys.executable, '-c',
         'from electronicload_tool_cli.cli import main; raise SystemExit(main())',
         'measure-log', '--simulate', '--text', '--interval-s', '0.001',
         '--count', '5'],
        cwd=root, env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, timeout=15,
        preexec_fn=lambda: os.close(1))
    assert process.returncode == 0
    assert b'Traceback' not in process.stderr
    assert b'Exception in thread' not in process.stderr
    assert b'terminal output is incomplete' in process.stderr


def test_cli_non_pipe_stdout_oserror_exits_3_and_stderr_oserror_keeps_result(monkeypatch):
    import errno
    import io
    import sys

    class FailingStream(io.StringIO):
        def write(self, text):
            raise OSError(errno.EIO, 'Input/output error')

        def flush(self):
            raise OSError(errno.EIO, 'Input/output error')

    stderr = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', FailingStream())
    monkeypatch.setattr(sys, 'stderr', stderr)
    assert main(['manifest']) == 3
    assert 'stdout output failed' in stderr.getvalue()

    stdout = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', stdout)
    monkeypatch.setattr(sys, 'stderr', FailingStream())
    assert main(['manifest']) == 0
    assert '"service"' in stdout.getvalue() or stdout.getvalue()


def test_cli_stdout_and_stderr_pipes_closed_exits_3():
    code, _, _ = _run_cli(['manifest'], close_stdout=True, close_stderr=True)
    assert code == 3


@pytest.mark.parametrize('arguments,expected', [
    (['--unsupported'], 2),
    (['measure', '--simulate', '--json'], 0),
])
def test_cli_stderr_pipe_closed_keeps_original_result(arguments, expected):
    code, stdout, _ = _run_cli(arguments, close_stderr=True)
    assert code == expected
    if expected == 0:
        assert b'"ok": true' in stdout


def test_cli_workflow_text_stdout_closed_keeps_incomplete_output_handling():
    code, _, stderr = _run_cli(
        ['measure-log', '--simulate', '--text', '--interval-s', '0.001',
         '--count', '5'],
        close_stdout=True)
    assert code == 0
    assert b'terminal output is incomplete' in stderr
    assert b'sample_count: 5' in stderr


def test_cli_csv_error_is_not_reported_as_stdout_failure(capsys, tmp_path):
    import json

    code = main(['measure-log', '--simulate', '--interval-s', '0.001',
                 '--count', '1', '--csv', str(tmp_path)])
    assert code == 3
    payload = json.loads(capsys.readouterr().out)
    assert payload['error']['code'] == 'workflow_csv_exists'


def test_open_csv_directory_permission_error_is_exists(monkeypatch, tmp_path):
    # Windows exclusive-create on an existing directory raises
    # PermissionError instead of FileExistsError; the classification must
    # not depend on the platform, and a permission failure elsewhere must
    # not be reported as an existing CSV.
    from pathlib import Path

    from electronicload_tool_core.errors import LoadError
    from electronicload_tool_core.workflow_csv import open_csv

    def deny(self, *args, **kwargs):
        raise PermissionError(13, 'Permission denied')

    monkeypatch.setattr(Path, 'open', deny)
    with pytest.raises(LoadError) as existing:
        open_csv(tmp_path)
    assert existing.value.code == 'workflow_csv_exists'
    with pytest.raises(PermissionError):
        open_csv(tmp_path / 'missing.csv')


@pytest.mark.parametrize('arguments', [['manifest'], ['capabilities', '--json']])
def test_cli_unbuffered_full_nonblocking_pipe_exits_3(arguments):
    # A full non-blocking pipe accepts 0 bytes; an unbuffered text stream
    # must not report that undelivered output as success.
    import os
    import subprocess
    import sys
    from pathlib import Path

    if os.name != 'posix':
        pytest.skip('non-blocking pipe is POSIX-specific')
    import fcntl
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env['PYTHONPATH'] = str(root / 'src') + os.pathsep + str(root)
    read_fd, write_fd = os.pipe()
    try:
        flags = fcntl.fcntl(write_fd, fcntl.F_GETFL)
        fcntl.fcntl(write_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            while True:
                os.write(write_fd, b'x' * 65536)
        except BlockingIOError:
            pass
        process = subprocess.Popen(
            [sys.executable, '-u', '-c',
             'from electronicload_tool_cli.cli import main; raise SystemExit(main())',
             *arguments],
            cwd=root, env=env, stdout=write_fd, stderr=subprocess.PIPE)
        os.close(write_fd)
        write_fd = None
        _, stderr = process.communicate(timeout=15)
    finally:
        if write_fd is not None:
            os.close(write_fd)
        os.close(read_fd)
    assert process.returncode == 3
    assert b'Traceback' not in stderr
    assert b'stdout output failed' in stderr


@pytest.mark.parametrize('written', [None, 0])
def test_cli_short_write_stream_exits_3(monkeypatch, written):
    import io
    import sys

    class ShortStream(io.StringIO):
        def write(self, text):
            super().write(text[:1])
            return written

    monkeypatch.setattr(sys, 'stdout', ShortStream())
    monkeypatch.setattr(sys, 'stderr', io.StringIO())
    assert main(['manifest']) == 3


def test_cli_short_write_stream_completes_remaining_text(monkeypatch):
    import io
    import json
    import sys

    class ShortStream(io.StringIO):
        def write(self, text):
            return super().write(text[:7])

    stream = ShortStream()
    monkeypatch.setattr(sys, 'stdout', stream)
    monkeypatch.setattr(sys, 'stderr', io.StringIO())
    assert main(['manifest']) == 0
    assert json.loads(stream.getvalue())['event'] == 'tool_manifest'


@pytest.mark.parametrize('encoding', ['utf-8-sig', 'utf-16'])
def test_unbuffered_manifest_preserves_stream_encoding(monkeypatch, encoding):
    import json

    monkeypatch.setenv('PYTHONIOENCODING', encoding)
    code, stdout, _ = _run_cli(['manifest'], unbuffered=True)
    assert code == 0
    # A second BOM between the JSON object and newline breaks parsing.
    assert json.loads(stdout.decode(encoding))['event'] == 'tool_manifest'
