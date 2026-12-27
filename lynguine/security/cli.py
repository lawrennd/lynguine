"""
Command-line interface for lynguine credentials.

Console script: ``lynguine-cred``. Also available as ``python -m lynguine.security``.

Master-key commands talk only to the OS keyring. Named credential commands
use CIP-0005 encrypted files. Default ``get`` prints metadata, not values.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

from .credentials import (
    CRYPTO_AVAILABLE,
    CredentialError,
    CredentialNotFoundError,
    delete_keyring_master_key,
    get_credential_manager,
    keyring_master_key_present,
    set_credential,
    set_keyring_master_key,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the ``lynguine-cred`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="lynguine-cred",
        description=(
            "Manage the lynguine master key (OS keyring) and named credentials "
            "(encrypted files under ~/.lynguine/credentials/)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    master = sub.add_parser(
        "master",
        help="Store, inspect, or delete the master key in the OS keyring",
    )
    master_sub = master.add_subparsers(dest="master_command", required=True)

    p_master_set = master_sub.add_parser(
        "set",
        help="Prompt twice and store the master key in the OS keyring",
    )
    p_master_set.set_defaults(func=cmd_master_set)

    p_master_status = master_sub.add_parser(
        "status",
        help="Report whether a master key is stored (never prints the key)",
    )
    p_master_status.set_defaults(func=cmd_master_status)

    p_master_delete = master_sub.add_parser(
        "delete",
        help="Delete the master key from the OS keyring after confirmation",
    )
    p_master_delete.set_defaults(func=cmd_master_delete)

    p_set = sub.add_parser("set", help="Store a named credential in encrypted files")
    p_set.add_argument("name", help="Credential key")
    p_set.add_argument(
        "--type",
        dest="credential_type",
        default=None,
        help="Optional registered credential type for validation",
    )
    source = p_set.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--file",
        dest="file",
        help="JSON object file to store",
    )
    source.add_argument(
        "--stdin",
        action="store_true",
        help="Read a JSON object from stdin",
    )
    p_set.set_defaults(func=cmd_set)

    p_list = sub.add_parser("list", help="List stored credential keys")
    p_list.set_defaults(func=cmd_list)

    p_get = sub.add_parser(
        "get",
        help="Show credential metadata (values only with --show)",
    )
    p_get.add_argument("name", help="Credential key")
    p_get.add_argument(
        "--show",
        action="store_true",
        help="Print the JSON value (opt-in; default is metadata only)",
    )
    p_get.set_defaults(func=cmd_get)

    p_delete = sub.add_parser("delete", help="Delete a named credential")
    p_delete.add_argument("name", help="Credential key")
    p_delete.set_defaults(func=cmd_delete)

    return parser


def cmd_master_set(_args: argparse.Namespace) -> int:
    """Store the master key in the OS keyring."""
    first = getpass.getpass("Master key: ")
    second = getpass.getpass("Confirm master key: ")
    if first != second:
        print("Master keys do not match.", file=sys.stderr)
        return 1
    if not first:
        print("Master key must not be empty.", file=sys.stderr)
        return 1
    set_keyring_master_key(first)
    print("Master key stored in the OS keyring.")
    return 0


def cmd_master_status(_args: argparse.Namespace) -> int:
    """Report present/absent without printing the key."""
    if keyring_master_key_present():
        print("master key (keyring): present")
    else:
        print("master key (keyring): absent")
    return 0


def cmd_master_delete(_args: argparse.Namespace) -> int:
    """Delete the master key after a confirmation prompt."""
    answer = input("Delete the lynguine master key from the OS keyring? [y/N] ")
    if answer.strip().lower() not in {"y", "yes"}:
        print("Cancelled.")
        return 1
    delete_keyring_master_key()
    print("Master key deleted from the OS keyring.")
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    """Persist a named credential to encrypted files."""
    _require_cryptography()
    payload = _load_credential_json(args)
    set_credential(args.name, payload, credential_type=args.credential_type)
    print(f"Stored credential {args.name}")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    """Print stored credential keys, one per line."""
    _require_cryptography()
    manager = get_credential_manager()
    for name in sorted(manager.list_credentials()):
        print(name)
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    """Print metadata, or the JSON value when ``--show`` is set."""
    _require_cryptography()
    manager = get_credential_manager()
    credential = manager.get_credential(args.name)
    value, meta = _split_credential_metadata(credential, args.name)
    if args.show:
        print(json.dumps(value, indent=2, default=str))
        return 0
    print(f"key: {meta['key']}")
    if meta.get("created_at"):
        print(f"created_at: {meta['created_at']}")
    if meta.get("updated_at"):
        print(f"updated_at: {meta['updated_at']}")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    """Delete a named credential."""
    _require_cryptography()
    manager = get_credential_manager()
    manager.delete_credential(args.name)
    print(f"Deleted credential {args.name}")
    return 0


def _require_cryptography() -> None:
    if not CRYPTO_AVAILABLE:
        raise CredentialError(
            "The cryptography package is not installed. "
            "Install with: pip install cryptography"
        )


def _load_credential_json(args: argparse.Namespace) -> Dict[str, Any]:
    if args.file:
        try:
            with open(args.file, encoding="utf-8") as handle:
                payload = json.load(handle)
        except OSError as exc:
            raise CredentialError(f"Cannot read credential file: {exc}") from exc
    else:
        payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise CredentialError("Credential JSON must be an object.")
    return payload


def _split_credential_metadata(
    credential: object,
    name: str,
) -> Tuple[Any, Dict[str, Optional[str]]]:
    """
    Separate a stored payload from encrypted-file metadata.

    Encrypted files wrap the user dict as ``{key, value, created_at, updated_at}``.
    Environment credentials are the user dict itself.
    """
    if (
        isinstance(credential, dict)
        and "value" in credential
        and "key" in credential
        and ("created_at" in credential or "updated_at" in credential)
    ):
        return credential["value"], {
            "key": credential.get("key") or name,
            "created_at": credential.get("created_at"),
            "updated_at": credential.get("updated_at"),
        }
    return credential, {"key": name, "created_at": None, "updated_at": None}


def main(argv: Optional[List[str]] = None) -> int:
    """
    Run the credentials CLI.

    :param argv: Argument list (defaults to ``sys.argv[1:]``)
    :return: Process exit code
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except CredentialNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except CredentialError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON: {exc}", file=sys.stderr)
        return 1
