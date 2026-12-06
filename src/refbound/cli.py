"""Local index, model, and retrieval commands."""

import argparse
import json
import sqlite3
import sys
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from refbound.database import SCHEMA_VERSION, connection, initialize
from refbound.embeddings import REPRESENTATION, ModelSettings, embedding_runtime
from refbound.inputs import InputError, Limits, RefboundError
from refbound.materialize import materialize
from refbound.model_artifacts import EMBEDDING, provision
from refbound.ranking import RetrievalSettings
from refbound.retrieval import query
from refbound.store import ingest, inspect, list_versions

_CONFIG_BYTES = 64 * 1024


@dataclass(frozen=True)
class Settings:
    database: Path
    limits: Limits
    model: ModelSettings
    retrieval: RetrievalSettings


def _settings(args: argparse.Namespace) -> Settings:
    database = Path("refbound.sqlite3")
    limits = Limits()
    model = ModelSettings()
    retrieval = RetrievalSettings()
    if args.config is not None:
        try:
            with args.config.open("rb") as file:
                raw = file.read(_CONFIG_BYTES + 1)
            if len(raw) > _CONFIG_BYTES:
                raise InputError("configuration exceeds the 64 KiB limit")
            data = tomllib.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as error:
            raise InputError(f"cannot read configuration: {error}") from error
        if data.keys() - {"index", "limits", "model", "retrieval"}:
            raise InputError(
                "supported configuration tables are [index], [limits], [model], and [retrieval]"
            )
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
        model_options = data.get("model", {})
        retrieval_options = data.get("retrieval", {})
        if not isinstance(model_options, dict) or not isinstance(retrieval_options, dict):
            raise InputError("[model] and [retrieval] must be TOML tables")
        if "root" in model_options:
            root = model_options["root"]
            if not isinstance(root, str) or not root or "\x00" in root:
                raise InputError("model.root must be a nonempty path string")
            model_options["root"] = args.config.parent / Path(root)
        try:
            limits = Limits(**overrides)
            model = ModelSettings(**model_options)
            retrieval = RetrievalSettings(**retrieval_options)
        except TypeError as error:
            raise InputError(f"invalid configuration setting: {error}") from error
    if args.model_root is not None:
        model = ModelSettings(args.model_root, model.batch_size, model.threads)
    return Settings(args.db if args.db is not None else database, limits, model, retrieval)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="refbound", description="Manage local documentation evidence"
    )
    parser.add_argument("--config", type=Path, help="local TOML configuration")
    parser.add_argument(
        "--model-root", type=Path, help="local directory for provisioned model files"
    )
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
    commands.add_parser(
        "provision-model", help="explicitly download and verify the pinned CPU model"
    )
    vectors = commands.add_parser(
        "build-vectors", help="activate vectors for one exact indexed version"
    )
    vectors.add_argument("package")
    vectors.add_argument("--version", required=True)
    search = commands.add_parser("query", help="rank candidates within one resolved version")
    search.add_argument("package")
    search.add_argument("question")
    search.add_argument("--version")
    search.add_argument("--lockfile", type=Path)
    search.add_argument("--symbol")
    search.add_argument("--mode", choices=("bm25", "dense", "hybrid"), default="hybrid")
    search.add_argument("--limit", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    exit_code = 0
    try:
        settings = _settings(args)
        db_path = settings.database
        if args.command == "init":
            result = {"schema_version": SCHEMA_VERSION, "journal_mode": initialize(db_path)}
        elif args.command == "ingest":
            binding = ingest(
                db_path,
                args.repo,
                args.repository,
                args.ref,
                args.package,
                args.version,
                settings.limits,
            )
            result = asdict(binding)
        elif args.command == "provision-model":
            try:
                provision(EMBEDDING, settings.model.directory)
            except RefboundError as error:
                raise RefboundError(f"{error}; retry with a clean --model-root") from error
            result = {
                "artifact_revision": EMBEDDING.revision,
                "files": len(EMBEDDING.files),
                "representation_fingerprint": REPRESENTATION.fingerprint(),
            }
        elif args.command == "build-vectors":
            with embedding_runtime(settings.model) as embedder:
                result = asdict(
                    materialize(
                        db_path,
                        args.package,
                        args.version,
                        settings.model.batch_size,
                        embedder.embed,
                    )
                )
        elif args.command == "query":
            with embedding_runtime(settings.model) as embedder:
                response = query(
                    db_path,
                    args.package,
                    args.question,
                    pin=args.version,
                    lockfile=args.lockfile,
                    symbol=args.symbol,
                    mode=args.mode,
                    result_limit=args.limit,
                    settings=settings.retrieval,
                    embed_query=lambda raw: embedder.embed([raw], query=True)[0],
                )
            result = asdict(response)
            if response.verdict == "RETRIEVAL_UNAVAILABLE":
                exit_code = 1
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
    return exit_code
