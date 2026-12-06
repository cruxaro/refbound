"""Measure fixed, handwritten synthetic calibration requests using the actual CPU model."""

import argparse
import json
import math
import os
import platform
import resource
import statistics
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from refbound.database import initialize
from refbound.embeddings import ModelSettings, embedding_runtime
from refbound.inputs import Limits
from refbound.materialize import materialize
from refbound.retrieval import Mode, QueryResult, query
from refbound.store import ingest

# Inputs and relevance judgments are fixed before the first ranked run.
_SHARED = {
    "archive": "Set --dry-run to display the artifacts scheduled for archival without copying any.",
    "workers": "worker_count sets the number of parallel processors. Use a small pool on laptops.",
    "lock": "A stale workspace lock raises RIDGE_LOCKED. Close the other process before retrying.",
    "retention": (
        "Completed staging files expire after seven days. The cleanup job runs each morning."
    ),
    "retries": "Transient transport failures are retried three times with exponential backoff.",
    "auth": (
        "The credential loader reads RIDGE_TOKEN from the environment. Restart after rotating it."
    ),
    "dryrun": (
        "The verify_only config key checks checksums without uploading. It is independent of "
        "archiving."
    ),
    "proxy": (
        "proxy.url specifies the forward gateway for outbound traffic. Authentication is optional."
    ),
    "buffer": (
        "Backpressure means producers wait when the upload queue is full. Reduce worker_count "
        "if memory is tight."
    ),
    "diagnostic": (
        "RidgeClient.inspect() emits local health diagnostics and queue occupancy before upload."
    ),
    "framing": (
        "A frame starts immediately after the operation code. " * 75
        + "FRAME_CRC means that the checksum trailer was rejected. Replace the damaged frame."
    ),
}
_VERSIONS = {
    "1.0": {
        "timeout": (
            "RidgeClient.open(timeout=5) sets a single timeout in seconds for the connection "
            "and response."
        ),
        "headers": "Use token_header to rename the authentication header in protocol version one.",
        "batch": (
            "set_batch_limit(100) limits the size of the outgoing batch to one hundred records."
        ),
        "journal": (
            "The legacy checkpoint log stores cursor positions in checkpoint.db during uploads."
        ),
    },
    "2.0": {
        "timeout": (
            "RidgeClient.connect() accepts ConnectBudget and ReadBudget as separate transport "
            "deadlines."
        ),
        "headers": (
            "The auth.header_name setting chooses the request header. The old token_header "
            "setting was removed."
        ),
        "batch": (
            "The maxRecords configuration key replaces set_batch_limit(). It counts records "
            "per upload."
        ),
        "journal": (
            "Resume markers are written to a recovery journal as soon as a batch is acknowledged."
        ),
    },
}


@dataclass(frozen=True)
class Case:
    version: str
    question: str
    relevance: dict[str, int]
    symbol: str | None = None


_CASES = (
    Case("1.0", "How do I change the legacy connection deadline?", {"timeout": 3}),
    Case("2.0", "Are connection and response deadlines configured separately?", {"timeout": 3}),
    Case("1.0", "What does --dry-run do when archiving?", {"archive": 3, "dryrun": 1}),
    Case("2.0", "Increasing the number of concurrent processors", {"workers": 3, "buffer": 1}),
    Case("1.0", "RIDGE_LOCKED after a worker crash", {"lock": 3}),
    Case("2.0", "How long until staging files are purged?", {"retention": 3}),
    Case("1.0", "Does the client try again if the network blips?", {"retries": 3}),
    Case("2.0", "Rotate the credential used to authenticate a request", {"auth": 3, "headers": 1}),
    Case("1.0", "Which config key chooses the gateway?", {"proxy": 3}, "proxy.url"),
    Case("1.0", "Where can I see the queue size before sending?", {"diagnostic": 3, "buffer": 1}),
    Case("2.0", "Replacement for set_batch_limit()", {"batch": 3}),
    Case("2.0", "Resume when a previous upload already acknowledged a batch", {"journal": 3}),
    Case("1.0", "What does error FRAME_CRC mean and how do I recover?", {"framing": 3}),
    Case("1.0", "Can the client decrypt a private backup without credentials?", {}),
    Case("9.0", "Where can I configure the proxy?", {}),
)
_VARIANTS: dict[str, tuple[Mode, bool]] = {
    "bm25": ("bm25", False),
    "dense": ("dense", False),
    "hybrid": ("hybrid", False),
    "hybrid_symbols": ("hybrid", True),
}
_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z",
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
        env=_ENV,
    ).stdout.strip()


def prepare(path: Path) -> dict[str, str]:
    repo = path.parent / "source"
    repo.mkdir()
    _git(repo, "init", "-q", "--initial-branch=main")
    _git(repo, "config", "user.name", "Synthetic Calibration")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    initialize(path)
    commits = {}
    for version, changed in _VERSIONS.items():
        for name, content in (_SHARED | changed).items():
            (repo / f"{name}.md").write_text(content + "\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", version)
        commit = _git(repo, "rev-parse", "HEAD")
        ingest(path, repo, "calibration/ridgepack", commit, "ridgepack", version, Limits())
        commits[version] = commit
    return commits


def _percentile(values: list[float], percentile: float) -> float:
    return sorted(values)[math.ceil(len(values) * percentile) - 1]


def _quality(
    cases: list[tuple[Case, QueryResult]], commits: dict[str, str]
) -> dict[str, float | int]:
    recalls, reciprocals, normalized = [], [], []
    wrong = returned = total = 0
    unanswerable_candidates = 0
    for case, result in cases:
        if result.verdict == "RETRIEVAL_UNAVAILABLE":
            raise RuntimeError(result.diagnostics)
        returned += len(result.evidence)
        total += result.candidate_count
        wrong += sum(
            item.scope.commit != commits.get(case.version) or item.scope.version != case.version
            for item in result.evidence
        )
        if not case.relevance:
            unanswerable_candidates += len(result.evidence)
            continue
        candidates = [
            max(case.relevance.get(Path(src.source_path).stem, 0) for src in item.occurrences)
            for item in result.evidence[:10]
        ]
        recalls.append(sum(grade > 0 for grade in candidates[:5]) / len(case.relevance))
        reciprocals.append(next((1 / rank for rank, grade in enumerate(candidates, 1) if grade), 0))
        ideal = sorted(case.relevance.values(), reverse=True)
        dcg = sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(candidates, 1))
        idcg = sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(ideal, 1))
        normalized.append(dcg / idcg)
    return {
        "recall_at_5": statistics.mean(recalls),
        "mrr_at_10": statistics.mean(reciprocals),
        "ndcg_at_10": statistics.mean(normalized),
        "wrong_version": wrong,
        "wrong_version_rate": wrong / max(returned, 1),
        "returned": returned,
        "unanswerable_candidates": unanswerable_candidates,
        "mean_distinct_candidates": total / len(cases),
    }


def measure(path: Path, model: ModelSettings, rounds: int, cold: str | None) -> dict[str, object]:
    if cold is not None:
        mode, symbols = _VARIANTS[cold]
        start = perf_counter()
        with embedding_runtime(model) as runtime:
            result = query(
                path,
                "ridgepack",
                _CASES[0].question,
                pin=_CASES[0].version,
                mode=mode,
                include_symbols=symbols,
                embed_query=lambda b: runtime.embed([b], query=True)[0],
            )
        if result.verdict != "RANKED_CANDIDATES" or not result.evidence:
            raise RuntimeError(result.diagnostics)
        return {"variant": cold, "cold_query_ms": 1000 * (perf_counter() - start)}
    commits = prepare(path)
    with embedding_runtime(model) as runtime:
        builds = []
        for version in _VERSIONS:
            start = perf_counter()
            stats = materialize(path, "ridgepack", version, model.batch_size, runtime.embed)
            elapsed = perf_counter() - start
            builds.append(
                {**asdict(stats), "seconds": elapsed, "chunks_per_second": stats.chunks / elapsed}
            )
        configurations = {}
        for variant, (mode, symbols) in _VARIANTS.items():
            durations: list[float] = []
            results: list[tuple[Case, QueryResult]] = []
            for _ in range(rounds):
                first_round = not results
                for case in _CASES:
                    start = perf_counter()
                    result = query(
                        path,
                        "ridgepack",
                        case.question,
                        pin=case.version,
                        mode=mode,
                        symbol=case.symbol,
                        include_symbols=symbols,
                        embed_query=lambda b: runtime.embed([b], query=True)[0],
                    )
                    durations.append(1000 * (perf_counter() - start))
                    if first_round:
                        results.append((case, result))
            configurations[variant] = {
                **_quality(results, commits),
                "p50_ms": statistics.median(durations),
                "p95_ms": _percentile(durations, 0.95),
                "warm_samples": len(durations),
            }
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "variants": configurations,
        "builds": builds,
        "database_bytes": path.stat().st_size,
        "peak_rss_bytes": peak if platform.system() == "Darwin" else peak * 1024,
        "cases": len(_CASES),
        "answerable": sum(bool(case.relevance) for case in _CASES),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_root", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--cold", choices=tuple(_VARIANTS))
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 20 or (args.cold and args.database is None):
        parser.error("use 1 to 20 rounds and supply a prepared --database for cold runs")
    settings = ModelSettings(args.model_root, args.batch_size, args.threads)
    if args.database is None:
        with TemporaryDirectory(prefix="refbound-m2-") as directory:
            output = measure(Path(directory) / "index.sqlite", settings, args.rounds, None)
    else:
        output = measure(args.database, settings, args.rounds, args.cold)
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
