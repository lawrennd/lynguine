"""CLI tests for lynguine-cred. Keyring and getpass are mocked."""

import io
import json
import os
from unittest.mock import MagicMock

import pytest

from lynguine.security.cli import main
from lynguine.security.credentials import (
    CRYPTO_AVAILABLE,
    CredentialManager,
    EncryptedFileCredentialProvider,
    EnvironmentCredentialProvider,
    set_credential_manager,
)


@pytest.fixture(autouse=True)
def restore_manager():
    """Restore the previous global manager after each CLI test."""
    from lynguine.security import credentials as credmod

    previous = credmod._global_manager
    yield
    set_credential_manager(previous)


@pytest.fixture
def fake_keyring(monkeypatch):
    store = {}
    mock_keyring = MagicMock()
    mock_keyring.get_password.side_effect = (
        lambda service, account: store.get((service, account))
    )

    def _set(service, account, password):
        store[(service, account)] = password

    def _delete(service, account):
        if (service, account) not in store:
            err = type("PasswordDeleteError", (Exception,), {})()
            raise err
        del store[(service, account)]

    mock_keyring.set_password.side_effect = _set
    mock_keyring.delete_password.side_effect = _delete
    monkeypatch.setattr(
        "lynguine.security.credentials.KEYRING_AVAILABLE", True
    )
    monkeypatch.setattr("lynguine.security.credentials.keyring", mock_keyring)
    return mock_keyring, store


def test_master_set_mismatch(monkeypatch, capsys, fake_keyring):
    mock_keyring, store = fake_keyring
    answers = iter(["one", "two"])
    monkeypatch.setattr(
        "lynguine.security.cli.getpass.getpass",
        lambda prompt: next(answers),
    )
    rc = main(["master", "set"])
    assert rc != 0
    assert store == {}
    mock_keyring.set_password.assert_not_called()
    assert "do not match" in capsys.readouterr().err.lower()


def test_master_set_and_status(monkeypatch, capsys, fake_keyring):
    mock_keyring, store = fake_keyring
    answers = iter(["laptop-secret", "laptop-secret"])
    monkeypatch.setattr(
        "lynguine.security.cli.getpass.getpass",
        lambda prompt: next(answers),
    )
    rc = main(["master", "set"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "laptop-secret" not in out
    mock_keyring.set_password.assert_called_once_with(
        "lynguine", "master_key", "laptop-secret"
    )

    rc = main(["master", "status"])
    assert rc == 0
    status = capsys.readouterr().out
    assert "present" in status
    assert "laptop-secret" not in status


def test_master_status_absent(capsys, fake_keyring):
    rc = main(["master", "status"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "absent" in out


def test_master_set_missing_keyring(monkeypatch, capsys):
    monkeypatch.setattr(
        "lynguine.security.credentials.KEYRING_AVAILABLE", False
    )
    monkeypatch.setattr("lynguine.security.credentials.keyring", None)
    answers = iter(["a", "a"])
    monkeypatch.setattr(
        "lynguine.security.cli.getpass.getpass",
        lambda prompt: next(answers),
    )
    rc = main(["master", "set"])
    assert rc != 0
    err = capsys.readouterr().err
    assert "lynguine[keychain]" in err


def test_master_delete_cancelled(monkeypatch, fake_keyring, capsys):
    mock_keyring, store = fake_keyring
    store[("lynguine", "master_key")] = "keep-me"
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    rc = main(["master", "delete"])
    assert rc != 0
    mock_keyring.delete_password.assert_not_called()
    assert store[("lynguine", "master_key")] == "keep-me"


def test_master_delete_confirms(monkeypatch, fake_keyring, capsys):
    mock_keyring, store = fake_keyring
    store[("lynguine", "master_key")] = "gone"
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    rc = main(["master", "delete"])
    assert rc == 0
    mock_keyring.delete_password.assert_called_once()
    out = capsys.readouterr().out
    assert "gone" not in out


@pytest.mark.skipif(not CRYPTO_AVAILABLE, reason="Cryptography library not available")
def test_set_from_file_persists(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LYNGUINE_MASTER_KEY", "cli-master")
    monkeypatch.setattr(
        "lynguine.security.credentials.KEYRING_AVAILABLE", False
    )
    cred_dir = tmp_path / "creds"
    env = EnvironmentCredentialProvider(prefix="CLI_FILE")
    enc = EncryptedFileCredentialProvider(
        storage_path=str(cred_dir),
        master_key="cli-master",
    )
    set_credential_manager(
        CredentialManager(providers=[env, enc], enable_cache=False)
    )

    payload_path = tmp_path / "oauth.json"
    secret = "shh-not-for-default-get"
    payload_path.write_text(
        json.dumps({"client_id": "abc", "client_secret": secret}),
        encoding="utf-8",
    )
    rc = main(["set", "google_sheets_oauth", "--file", str(payload_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert secret not in out
    assert env.get_credential("google_sheets_oauth") is None

    enc2 = EncryptedFileCredentialProvider(
        storage_path=str(cred_dir),
        master_key="cli-master",
    )
    manager2 = CredentialManager(
        providers=[EnvironmentCredentialProvider(prefix="CLI_FILE2"), enc2],
        enable_cache=False,
    )
    retrieved = manager2.get_credential("google_sheets_oauth")
    assert retrieved["value"]["client_secret"] == secret

    rc = main(["get", "google_sheets_oauth"])
    assert rc == 0
    meta = capsys.readouterr().out
    assert "google_sheets_oauth" in meta
    assert secret not in meta

    rc = main(["get", "google_sheets_oauth", "--show"])
    assert rc == 0
    shown = capsys.readouterr().out
    assert secret in shown

    rc = main(["list"])
    assert rc == 0
    listed = capsys.readouterr().out
    assert "google_sheets_oauth" in listed
    assert secret not in listed


@pytest.mark.skipif(not CRYPTO_AVAILABLE, reason="Cryptography library not available")
def test_set_from_stdin(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LYNGUINE_MASTER_KEY", "cli-master")
    monkeypatch.setattr(
        "lynguine.security.credentials.KEYRING_AVAILABLE", False
    )
    env = EnvironmentCredentialProvider(prefix="CLI_STDIN")
    enc = EncryptedFileCredentialProvider(
        storage_path=str(tmp_path),
        master_key="cli-master",
    )
    set_credential_manager(
        CredentialManager(providers=[env, enc], enable_cache=False)
    )
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"token": "stdin-secret"}))
    )
    rc = main(["set", "api", "--stdin"])
    assert rc == 0
    assert "stdin-secret" not in capsys.readouterr().out
    retrieved = enc.get_credential("api")
    assert retrieved["value"] == {"token": "stdin-secret"}


@pytest.mark.skipif(not CRYPTO_AVAILABLE, reason="Cryptography library not available")
def test_set_without_master_key_does_not_write_env(
    monkeypatch, capsys
):
    monkeypatch.delenv("LYNGUINE_MASTER_KEY", raising=False)
    monkeypatch.setattr(
        "lynguine.security.credentials.KEYRING_AVAILABLE", False
    )
    env = EnvironmentCredentialProvider(prefix="CLI_NOMK")
    set_credential_manager(CredentialManager(providers=[env], enable_cache=False))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"a": 1})))
    rc = main(["set", "foo", "--stdin"])
    assert rc != 0
    err = capsys.readouterr().err
    assert "LYNGUINE_MASTER_KEY" in err
    assert env.get_credential("foo") is None
    assert os.environ.get("CLI_NOMK_FOO") is None


def test_module_entry_point_exports_main():
    from lynguine.security.cli import main as cli_main
    import lynguine.security.__main__ as module_main

    assert module_main.main is cli_main
