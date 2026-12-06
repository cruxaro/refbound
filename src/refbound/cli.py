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
from refbound.model_artifacts import EMBEDDING, RERANKER, provision
from refbound.policy import DEFAULT_POLICY
from refbound.ranking import RetrievalSettings
from refbound.reranker import RERANKER_FINGERPRINT, RerankSettings, reranking_runtime
from refbound.retrieval import TrustRun, query
from refbound.store import CitationReference, ingest, inspect, list_versions, verify_citation

_CONFIG_BYTES = 64 * 1024


@dataclass(frozen=True)
class Settings:
    database: Path
    limits: Limits
    model: ModelSettings
    retrieval: RetrievalSettings
    reranker: RerankSettings
    policy: Path


def _settings(args: argparse.Namespace) -> Settings:
    database = Path("refbound.sqlite3")
    limits = Limits()
    model = ModelSettings()
    retrieval = RetrievalSettings()
    reranker = RerankSettings()
    policy = DEFAULT_POLICY
    if args.config is not None:
        try:
            with args.config.open("rb") as file:
                raw = file.read(_CONFIG_BYTES + 1)
            if len(raw) > _CONFIG_BYTES:
                raise InputError("configuration exceeds the 64 KiB limit")
            data = tomllib.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as error:
            raise InputError(f"cannot read configuration: {error}") from error
        if data.keys() - {"index", "limits", "model", "retrieval", "reranker", "evidence"}:
            raise InputError(
                "use [index], [limits], [model], [retrieval], [reranker], or [evidence]"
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
        rerank_options = data.get("reranker", {})
        evidence = data.get("evidence", {})
        if not all(
            isinstance(item, dict)
            for item in (
                model_options,
                retrieval_options,
                rerank_options,
                evidence,
            )
        ):
            raise InputError("[model], [retrieval], [reranker], and [evidence] must be TOML tables")
        if evidence.keys() - {"policy"}:
            raise InputError("[evidence] accepts only policy")
        if "policy" in evidence:
            selected = evidence["policy"]
            if not isinstance(selected, str) or not selected or "\x00" in selected:
                raise InputError("evidence.policy must be a nonempty path string")
            policy = args.config.parent / Path(selected)
        if "root" in model_options:
            root = model_options["root"]
            if not isinstance(root, str) or not root or "\x00" in root:
                raise InputError("model.root must be a nonempty path string")
            model_options["root"] = args.config.parent / Path(root)
        try:
            limits = Limits(**overrides)
            model = ModelSettings(**model_options)
            retrieval = RetrievalSettings(**retrieval_options)
            reranker = RerankSettings(**rerank_options)
        except TypeError as error:
            raise InputError(f"invalid configuration setting: {error}") from error
    if args.model_root is not None:
        model = ModelSettings(args.model_root, model.batch_size, model.threads)
    return Settings(
        args.db if args.db is not None else database, limits, model, retrieval, reranker, policy
    )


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
    models = commands.add_parser(
        "provision-model", help="explicitly download and verify the pinned CPU model"
    )
    models.add_argument("kind", nargs="?", choices=("embedding", "reranker"), default="embedding")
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
    search.add_argument(
        "--retrieval-only", action="store_true", help="return the M2 candidate ranking"
    )
    search.add_argument(
        "--policy", type=Path, help="select a compatible calibrated evidence policy"
    )
    search.add_argument("--diagnostic-candidates", action="store_true")
    verify = commands.add_parser("verify-citation", help="verify one exported citation")
    verify.add_argument("package")
    verify.add_argument("--version", required=True)
    verify.add_argument("citation", help="citation JSON file or - for stdin")
    return parser


def _citation_input(name: str) -> tuple[CitationReference, str]:
    try:
        if name == "-":
            raw = sys.stdin.buffer.read(524289)
        else:
            path = Path(name)
            if not path.is_file():
                raise InputError("citation input must be a regular JSON file or stdin")
            with path.open("rb") as source:
                raw = source.read(524289)
        if len(raw) > 524288:
            raise InputError("citation input exceeds 512 KiB")
        supplied = json.loads(raw)
        return CitationReference(**supplied["reference"]), supplied["quote"]
    except (OSError, TypeError, ValueError, KeyError, RecursionError) as error:
        raise InputError(
            "provide an exported citation object with its reference and quote"
        ) from error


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
            manifest = RERANKER if args.kind == "reranker" else EMBEDDING
            try:
                provision(manifest, settings.model.root.resolve() / args.kind)
            except RefboundError as error:
                raise RefboundError(f"{error}; retry with a clean --model-root") from error
            result = {
                "artifact_revision": manifest.revision,
                "files": len(manifest.files),
                "representation_fingerprint": (
                    RERANKER_FINGERPRINT if manifest is RERANKER else REPRESENTATION.fingerprint()
                ),
            }
            if manifest is RERANKER:
                result["reranker_fingerprint"] = RERANKER_FINGERPRINT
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
            retrieval_only = args.retrieval_only or args.mode != "hybrid"
            if retrieval_only and (args.policy is not None or args.diagnostic_candidates):
                raise InputError(
                    "select hybrid evidence mode for a policy or diagnostic candidates"
                )
            with (
                embedding_runtime(settings.model) as embedder,
                reranking_runtime(settings.model.root, settings.reranker) as reranker,
            ):
                trust = (
                    None
                    if retrieval_only
                    else TrustRun(
                        reranker.score,
                        settings.reranker,
                        args.policy or settings.policy,
                        args.diagnostic_candidates,
                    )
                )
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
                    trust=trust,
                )
            result = asdict(response)
            if response.verdict == "RETRIEVAL_UNAVAILABLE":
                exit_code = 1
        elif args.command == "verify-citation":
            try:
                ref, quote = _citation_input(args.citation)
                citation = verify_citation(db_path, args.package, args.version, ref, quote)
                result = {"citation_status": "verified", "citation": asdict(citation)}
            except InputError as error:
                result = {
                    "citation_status": "invalid",
                    "diagnostics": [
                        {"code": "CITATION_INPUT_INVALID", "message": str(error)[:500]}
                    ],
                }
                exit_code = 2
            except (RefboundError, OSError, UnicodeError, sqlite3.Error) as error:
                result = {
                    "citation_status": "invalid",
                    "diagnostics": [{"code": "CITATION_INVALID", "message": str(error)[:500]}],
                }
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
