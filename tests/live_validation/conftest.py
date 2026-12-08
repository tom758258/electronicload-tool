"""Fixtures for the PowerShell validation test package."""
import pytest

from ._support import _script_runner


@pytest.fixture
def run_script(tmp_path):
    return _script_runner(tmp_path)
