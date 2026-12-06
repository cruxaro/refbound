"""Initial local database commands."""

import argparse
import json
import sqlite3
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path

from refbound.database import SCHEMA_VERSION, connection, initialize
from refbound.inputs import InputError, Limits, RefboundError
from refbound.store import ingest, inspect, list_versions

_CONFIG_BYTES = 64 * 1024


def _settings(args: argparse.Namespace) -> tuple[Path, Limits]:
    database = Path("refbound.sqlite3")
    limits = Limits()
    if args.config is not None:
        try:
            with args.config.open("rb") as file:
                raw = file.read(_CONFIG_BYTES + 1)
            if len(raw) > _CONFIG_BYTES:
                raise InputError("configuration exceeds the 64 KiB limit")
            data = tomllib.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as error:
            raise InputError(f"cannot read configuration: {error}") from error
        if data.keys() - {"index", "limits"}:
            raise InputError("supported configuration tables are [index] and [limits]")
        index = data.get("index", {})
        if not isinstance(index, dict) or index.keys() - {"path"}:
            raise InputError("[index] accepts only path")
        if "path" in index:
            value = index["path"]
            if not isinstance(value, str) or not value or "\x00" in value:
                raise InputError("index.path must be a nonempty path string")
            database = args.config.parent / Path(value)
        overrides = data.get("limits", {})
        if not isinstance(overrides, dict):
            raise InputError("[limits] must be a TOML table")
        try:
            limits = Limits(**overrides)
        except TypeError as error:
            raise InputError(f"invalid [limits] setting: {error}") from error
    return args.db if args.db is not None else database, limits


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="refbound", description="Manage local documentation evidence"
    )
    parser.add_argument("--config", type=Path, help="local TOML configuration")
    parser.add_argument(
        "--db", type=Path, help="SQLite file (overrides config; default refbound.sqlite3)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="initialize or migrate a database")
    index = commands.add_parser("ingest", help="publish a committed local Git snapshot")
    index.add_argument("--repo", type=Path, required=True, help="local Git repository root")
    index.add_argument("--repository", required=True, help="repository identity as namespace/name")
    index.add_argument("--ref", required=True, help="local ref or full commit ID")
    index.add_argument("--package", required=True, help="package distribution name")
    index.add_argument("--version", required=True, help="exact PEP 440 version")
    commands.add_parser("list", help="list exact package bindings and commits")
    commands.add_parser("inspect", help="verify integrity and show snapshot statistics")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        db_path, limits = _settings(args)
        if args.command == "init":
            result = {"schema_version": SCHEMA_VERSION, "journal_mode": initialize(db_path)}
        elif args.command == "ingest":
            binding = ingest(
                db_path, args.repo, args.repository, args.ref, args.package, args.version, limits
            )
            result = asdict(binding)
        else:
            with connection(db_path) as db:
                if args.command == "list":
                    result = {"bindings": [asdict(binding) for binding in list_versions(db)]}
                else:
                    result = {"integrity": "ok", **asdict(inspect(db))}
    except InputError as error:
        print(f"refbound: {str(error)[:500]!r}", file=sys.stderr)
        return 2
    except (RefboundError, OSError, sqlite3.Error) as error:
        detail = str(error)[:500]
        if isinstance(error, sqlite3.OperationalError) and "locked" in detail:
            detail += "; retry when the other database writer finishes"
        print(f"refbound: {detail!r}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("refbound: interrupted", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0
