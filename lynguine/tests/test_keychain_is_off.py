"""The tests never use the real OS credential store.

Backlog: 2027-01-01_tests-read-real-keychain.

These ask which backend is in use. They do not look anything up, so they are safe to
run if the protection in ``conftest.py`` is missing.
"""
import subprocess
import sys

import pytest

keyring = pytest.importorskip("keyring")


def test_tests_use_the_null_backend():
    assert type(keyring.get_keyring()).__module__ == "keyring.backends.null"


def test_processes_started_by_tests_use_the_null_backend():
    code = "import keyring; print(type(keyring.get_keyring()).__module__)"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "keyring.backends.null"
