"""Freeze source-labeled cases, fit M3 on calibration only, and measure paired results."""

import argparse
import itertools
import json
import math
import os
import re
import resource
import statistics
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter
from typing import Any

from m3_cases import CASES, SYNTHETIC, Case

from refbound.database import connection, initialize
from refbound.embeddings import REPRESENTATION, Embedded, ModelSettings, embedding_runtime
from refbound.inputs import Limits
from refbound.materialize import materialize
from refbound.model_artifacts import RERANKER
from refbound.policy import (
    DEFAULT_POLICY,
    POLICY_SCHEMA,
    RULES,
    Calibration,
    Decision,
    Thresholds,
    decide,
    digest_json,
    retrieval_fingerprint,
)
from refbound.ranking import RetrievalSettings, query_symbols
from refbound.reranker import RERANKER_FINGERPRINT, Relevance, RerankSettings, reranking_runtime
from refbound.retrieval import Evidence, Mode, QueryResult, TrustRun, query
from refbound.signals import (
    FEATURE_VERSION,
    CandidateSignals,
    candidate_signals,
    facets,
    reranker_input,
)
from refbound.store import Citation, ingest, lookup_version, verify_citation

_HTTPX = {
    "0.27.2": "609df7ecc0f7cb10a1c998aa9c269bba77337c5f",
    "0.28.1": "26d48e0634e6ee9cdc0533996db289ce4b430177",
}
_VARIANTS: dict[str, tuple[Mode, bool]] = {
    "bm25": ("bm25", False),
    "dense": ("dense", False),
    "hybrid": ("hybrid", False),
    "symbols": ("hybrid", True),
    "reranked": ("hybrid", True),
}
_RERANK = RerankSettings()
_RETRIEVAL = RetrievalSettings()
_MANIFEST = Path(__file__).with_name("m3-manifest.json")


@dataclass(frozen=True)
class Span:
    path: str
    start: int
    end: int
    grade: int


@dataclass(frozen=True)
class Label:
    case: Case
    commit: str | None
    spans: tuple[Span, ...]


@dataclass(frozen=True)
class Observation:
    label: Label
    reranked: QueryResult
    candidates: tuple[CandidateSignals, ...]
    parts: tuple[str, ...]
    hints: frozenset[str]


def ensure_split(cases: tuple[Case, ...]) -> None:
    distinct = set()
    groups: dict[str, str] = {}
    terms: dict[str, list[set[str]]] = {"calibration": [], "held_out": []}
    for case in cases:
        if groups.setdefault(case.group, case.split) != case.split:
            raise ValueError("related case group crosses the split")
        words = re.findall(r"[a-z0-9_]+", case.question.lower())
        identity = (case.package, case.version, tuple(words))
        if identity in distinct:
            raise ValueError("duplicate labeled question")
        distinct.add(identity)
        terms[case.split].append(set(words))
    if any(
        len(a & b) / len(a | b) >= 0.82 for a in terms["calibration"] for b in terms["held_out"]
    ):
        raise ValueError("near-duplicate questions cross the split")


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z",
    }
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    ).stdout.strip()


def prepare(root: Path) -> Path:
    database = root / "basalt.sqlite"
    source = root / "source"
    source.mkdir()
    _git(source, "init", "-q", "--initial-branch=main")
    _git(source, "config", "user.name", "Synthetic Calibration")
    _git(source, "config", "user.email", "fixture@example.invalid")
    initialize(database)
    for index, version in enumerate(("1.0", "2.0")):
        for name, variants in SYNTHETIC.items():
            (source / f"{name}.md").write_text(variants[index] + "\n", encoding="utf-8")
        _git(source, "add", "-A")
        _git(source, "commit", "-qm", version)
        ingest(
            database,
            source,
            "calibration/basalt",
            _git(source, "rev-parse", "HEAD"),
            "basalt",
            version,
            Limits(),
        )
    return database


def labels(synthetic: Path, httpx: Path) -> tuple[Label, ...]:
    """Resolve handwritten anchors from committed bytes without calling retrieval or models."""
    ensure_split(CASES)
    labeled = []
    with connection(synthetic) as synth, connection(httpx) as real:
        for case in CASES:
            db = real if case.package == "httpx" else synth
            scope = lookup_version(db, case.package, case.version)
            if scope is None:
                if case.label != "unavailable":
                    raise ValueError(
                        f"required snapshot is missing for {case.package} {case.version}"
                    )
                labeled.append(Label(case, None, ()))
                continue
            if case.label == "unavailable" or (
                case.package == "httpx" and scope.commit != _HTTPX[case.version]
            ):
                raise ValueError("source snapshot differs from the authored case")
            spans = []
            for anchor in case.answers:
                file_id, raw = db.execute(
                    "SELECT id, original FROM source_files WHERE snapshot_id = ? AND path = ?",
                    (scope.snapshot_id, anchor.path),
                ).fetchone()
                literal = anchor.literal.encode("utf-8")
                start = raw.find(literal) if literal else 0
                end = start + len(literal) if literal else len(raw)
                if (
                    start < 0
                    or (literal and raw.count(literal) != 1)
                    or not db.execute(
                        "SELECT 1 FROM occurrences WHERE file_id = ? "
                        "AND start_byte <= ? AND end_byte >= ?",
                        (file_id, start, end),
                    ).fetchone()
                ):
                    raise ValueError(f"anchor is not unique and inside one source span: {anchor}")
                spans.append(Span(anchor.path, start, end, anchor.grade))
            labeled.append(Label(case, scope.commit, tuple(spans)))
    return tuple(labeled)


def manifest(rows: tuple[Label, ...]) -> dict[str, object]:
    return {
        split: {
            "count": len(part),
            "sha256": digest_json([asdict(item) for item in part]),
            "groups": sorted({item.case.group for item in part}),
        }
        for split in ("calibration", "held_out")
        if (part := [item for item in rows if item.case.split == split])
    }


def _grades(label: Label, evidence: tuple[Evidence, ...], ranker: bool) -> list[set[int]]:
    return [
        {
            index
            for index, span in enumerate(label.spans)
            if item.scope.commit == label.commit
            and any(
                occurrence.source_path == span.path
                and occurrence.start_byte <= span.start
                and occurrence.end_byte >= span.end
                for occurrence in (item.occurrences[:1] if ranker else item.occurrences)
            )
        }
        for item in evidence[:10]
    ]


def ranking(
    rows: list[tuple[Label, tuple[Evidence, ...]]], reranked: bool
) -> dict[str, float | int]:
    recalls, ranks, ndcgs = [], [], []
    for label, items in rows:
        if not label.spans:
            continue
        grades = _grades(label, items, reranked)
        recalls.append(len(set().union(*grades[:5])) / len(label.spans))
        ranks.append(next((1 / rank for rank, hit in enumerate(grades, 1) if hit), 0))
        seen: set[int] = set()
        dcg = 0.0
        for rank, indices in enumerate(grades, 1):
            gains = [label.spans[index].grade for index in indices - seen]
            dcg += ((2 ** max(gains) - 1) / math.log2(rank + 1)) if gains else 0.0
            seen.update(indices)
        ideal = sum(
            (2**span.grade - 1) / math.log2(rank + 1)
            for rank, span in enumerate(sorted(label.spans, key=lambda span: -span.grade), 1)
        )
        ndcgs.append(min(dcg / ideal, 1))
    return {
        "answerable": len(recalls),
        "recall_at_5": statistics.mean(recalls),
        "mrr_at_10": statistics.mean(ranks),
        "ndcg_at_10": statistics.mean(ndcgs),
    }


def _observe(label: Label, result: QueryResult) -> Observation:
    case = label.case
    parts = facets(case.question)
    hints = query_symbols(case.question, None) - ({case.symbol} if case.symbol else set())
    rows = []
    for item in result.evidence:
        hit = item.reranker
        if hit is None:
            raise ValueError("reranked observation lacks its score")
        rows.append(
            candidate_signals(
                item.candidate_id,
                parts,
                case.question,
                case.symbol,
                item.occurrences[0],
                Relevance(hit.score, hit.query_truncated, hit.passage_truncated),
                frozenset(item.components),
            )
        )
    return Observation(label, result, tuple(rows), parts, hints)


def _decide(
    observation: Observation, threshold: Thresholds
) -> tuple[Decision, tuple[Evidence, ...]]:
    result = decide(
        observation.candidates,
        observation.parts,
        observation.label.case.symbol,
        observation.hints,
        any(note.code == "QUERY_EMBEDDING_TRUNCATED" for note in observation.reranked.diagnostics),
        threshold,
        _RETRIEVAL.result_limit,
    )
    selected = tuple(
        replace(item, occurrences=item.occurrences[:1])
        for item in observation.reranked.evidence
        if item.candidate_id in result.accepted
    )
    return result, selected


def operating_point(
    observations: list[Observation], threshold: Thresholds
) -> tuple[dict[str, float | int], list[tuple[Label, tuple[Evidence, ...]]]]:
    accepted = correct = bad_none = none = ta = predicted_none = 0
    resolved = [item for item in observations if item.label.case.label != "unavailable"]
    results: list[tuple[Label, tuple[Evidence, ...]]] = []
    for observation in observations:
        label = observation.label
        if label.case.label == "unavailable":
            results.append((label, ()))
            continue
        decision, selected = _decide(observation, threshold)
        results.append((label, selected))
        expected_none = label.case.label == "none"
        none += expected_none
        predicted_none += decision.verdict == "INSUFFICIENT_EVIDENCE"
        ta += expected_none and decision.verdict == "INSUFFICIENT_EVIDENCE"
        if not selected:
            continue
        accepted += 1
        bad_none += expected_none
        judged = _grades(label, selected, True)
        expected = "SUFFICIENT_EVIDENCE" if label.case.label == "full" else "PARTIAL_EVIDENCE"
        correct += (
            not expected_none
            and decision.verdict == expected
            and all(judged)
            and len(set().union(*judged)) == len(label.spans)
        )
    false = accepted - correct
    n = len(resolved)
    return (
        {
            "n": n,
            "accepted": accepted,
            "correct": correct,
            "incorrect": false,
            "precision": correct / accepted if accepted else 0,
            "coverage": accepted / n,
            "selective_risk": false / accepted if accepted else 0,
            "false_acceptance_rate": false / n,
            "unanswerable_false_accepts": bad_none,
            "insufficient_precision": ta / predicted_none if predicted_none else 0,
            "insufficient_recall": ta / none if none else 0,
            "insufficient_tp": ta,
            "insufficient_predicted": predicted_none,
            "unanswerable": none,
            "utility": correct - 4 * false,
        },
        results,
    )


def fit(observations: list[Observation]) -> tuple[Thresholds, dict[str, object]]:
    sweep = []
    for score, overlap, margin in itertools.product(
        (-5.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0),
        (0.40, 0.50, 0.60, 0.70, 0.80),
        (0.0, 0.25, 0.75),
    ):
        trial = Thresholds(score, overlap, margin)
        stats, _ = operating_point(observations, trial)
        sweep.append((trial, stats))
    sensitivity = {}
    selected = None
    for penalty in (2, 4, 8):
        threshold, stats = max(
            sweep,
            key=lambda row: (
                row[1]["correct"] - penalty * row[1]["incorrect"],
                row[1]["precision"],
                row[1]["accepted"],
                row[0].score,
                row[0].overlap,
                row[0].margin,
            ),
        )
        sensitivity[str(penalty)] = {
            **stats,
            "selected_utility": stats["correct"] - penalty * stats["incorrect"],
            "thresholds": asdict(threshold),
        }
        if penalty == 4:
            selected = threshold
            if not stats["accepted"] or stats["utility"] <= 0:
                raise ValueError("the calibrated policy failed to beat an all-abstain baseline")
    assert selected is not None
    # A fixed score slice gives reproducible risk and coverage points.
    curve = []
    for score in (-5.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0):
        trial = replace(selected, score=score)
        stats, _ = operating_point(observations, trial)
        curve.append({"thresholds": asdict(trial), **stats})
    return selected, {"sensitivity": sensitivity, "risk_coverage": curve, "trials": len(sweep)}


def _latency(samples: list[float]) -> dict[str, float]:
    return {
        "p50_ms": statistics.median(samples),
        "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
    }


def measure(root: Path, httpx: Path, models: Path) -> dict[str, Any]:
    synthetic = root / "basalt.sqlite"
    labeled = labels(synthetic, httpx)
    frozen = manifest(labeled)
    if frozen != json.loads(_MANIFEST.read_text()):
        raise ValueError("label spans or split differ from the frozen manifest")
    cases = [row for row in labeled if row.case.split == "calibration"]
    ranking_inputs: dict[str, list[tuple[Label, tuple[Evidence, ...]]]] = {}
    latencies: dict[str, list[float]] = {}
    observations = []
    cached_integrity: dict[Citation, bool] = {}

    def db_path(package: str) -> Path:
        return httpx if package == "httpx" else synthetic

    def audit(rows: list[tuple[Label, tuple[Evidence, ...]]]) -> dict[str, int]:
        wrong = citations = valid = count = 0
        for label, items in rows:
            count += len(items)
            for item in items:
                wrong += (
                    item.scope.version != label.case.version or item.scope.commit != label.commit
                )
                for source in item.occurrences:
                    citations += 1
                    ref = source.reference
                    if ref is None:
                        continue
                    if source not in cached_integrity:
                        cached_integrity[source] = source == verify_citation(
                            db_path(label.case.package),
                            label.case.package,
                            label.case.version,
                            ref,
                            source.quote,
                        )
                    valid += cached_integrity[source]
        return {
            "wrong": wrong,
            "returned": count,
            "verified_citations": valid,
            "citations": citations,
        }

    with (
        embedding_runtime(ModelSettings(models)) as embedding,
        reranking_runtime(models, _RERANK) as reranker,
    ):
        for version in ("1.0", "2.0"):
            materialize(synthetic, "basalt", version, 8, embedding.embed)
        for name, (mode, symbols) in _VARIANTS.items():
            samples: list[float] = []
            output = []
            for row in cases:
                case = row.case
                start = perf_counter()
                result = query(
                    db_path(case.package),
                    case.package,
                    case.question,
                    pin=case.version,
                    symbol=case.symbol,
                    mode=mode,
                    include_symbols=symbols,
                    settings=_RETRIEVAL,
                    result_limit=20 if name == "reranked" else 10,
                    embed_query=lambda raw: embedding.embed([raw], query=True)[0],
                    trust=TrustRun(reranker.score) if name == "reranked" else None,
                )
                samples.append((perf_counter() - start) * 1000)
                if result.verdict == "RETRIEVAL_UNAVAILABLE":
                    raise RuntimeError(f"{case.group}: {result.diagnostics}")
                output.append((row, result.evidence[:10]))
                if name == "reranked":
                    observations.append(_observe(row, result))
            ranking_inputs[name] = output
            latencies[name] = samples
        sample = next(row for row in observations if row.label.case.package == "httpx")
        passages = [reranker_input(item.occurrences[0]) for item in sample.reranked.evidence]
        reranker_time = {}
        for n in (4, 8, 20):
            durations = []
            for _ in range(5):
                start = perf_counter()
                reranker.score(sample.label.case.question, passages[:n])
                durations.append(1000 * (perf_counter() - start))
            reranker_time[str(n)] = _latency(durations)

        threshold, sweep = fit(observations)
        held = frozen["calibration"]
        assert isinstance(held, dict)
        count = Counter(case.case.label for case in cases)
        policy = Calibration(
            POLICY_SCHEMA,
            RERANKER.repository,
            RERANKER.revision,
            RERANKER_FINGERPRINT,
            REPRESENTATION.fingerprint(),
            retrieval_fingerprint("hybrid", _RETRIEVAL, _RERANK, True),
            FEATURE_VERSION,
            held["sha256"],
            {key: count[key] for key in ("full", "partial", "none", "unavailable")},
            threshold,
            RULES,
        )
        (root / "m3-v1.json").write_text(
            json.dumps(asdict(policy), indent=2, sort_keys=True) + "\n"
        )
        trust_times = []
        selected = []
        for observed in observations:
            start = perf_counter()
            decision, evidence = _decide(observed, threshold)
            trust_times.append((perf_counter() - start) * 1000)
            selected.append((observed.label, evidence))
        ranking_inputs["accepted"] = selected
        latencies["accepted"] = [
            first + second for first, second in zip(latencies["reranked"], trust_times, strict=True)
        ]
        summary: dict[str, Any] = {}
        for variant, output_rows in ranking_inputs.items():
            summary[variant] = {}
            for package in ("all", "basalt", "httpx"):
                indices = [
                    i
                    for i, (label, _) in enumerate(output_rows)
                    if (package == "all" or label.case.package == package)
                ]
                part = [output_rows[i] for i in indices]
                summary[variant][package] = {
                    **ranking(part, variant in {"reranked", "accepted"}),
                    **audit(part),
                    **_latency([latencies[variant][i] for i in indices]),
                }
        return {
            "counts": dict(count),
            "thresholds": asdict(threshold),
            "sweep": sweep,
            "variants": summary,
            "rerank_latency": reranker_time,
            "memory_bytes_darwin": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "decisions": {
                package: operating_point(
                    [
                        row
                        for row in observations
                        if package == "all" or row.label.case.package == package
                    ],
                    threshold,
                )[0]
                for package in ("all", "basalt", "httpx")
            },
        }


def resource_probe(
    database: Path, models: Path, sequential: bool, variant: str
) -> dict[str, object]:
    start = perf_counter()
    times = []
    mode, symbols = _VARIANTS.get(variant, ("hybrid", True))
    with (
        embedding_runtime(ModelSettings(models)) as embedding,
        reranking_runtime(models, _RERANK) as reranker,
    ):

        def embed(raw: bytes) -> Embedded:
            value = embedding.embed([raw], query=True)[0]
            if sequential:
                embedding.close()
            return value

        for _ in range(4):
            began = perf_counter()
            trust = (
                TrustRun(
                    reranker.score, policy_path=DEFAULT_POLICY if variant == "accepted" else None
                )
                if variant in {"accepted", "reranked"}
                else None
            )
            result = query(
                database,
                "httpx",
                "How can I disable a timeout for one request?",
                pin="0.28.1",
                mode=mode,
                include_symbols=symbols,
                embed_query=embed,
                trust=trust,
            )
            if result.verdict == "RETRIEVAL_UNAVAILABLE":
                raise RuntimeError(result.diagnostics)
            times.append(1000 * (perf_counter() - began))
            if sequential:
                reranker.close()
    return {
        "cold_ms": times[0],
        "warm": _latency(times[1:]),
        "peak_rss_darwin": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "total_ms": 1000 * (perf_counter() - start),
        "sequential": sequential,
        "variant": variant,
        "verdict": result.verdict,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("freeze", "measure", "resources"))
    parser.add_argument("work", type=Path)
    parser.add_argument("httpx", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("--sequential", action="store_true")
    parser.add_argument("--variant", choices=(*_VARIANTS, "accepted"), default="accepted")
    args = parser.parse_args()
    if args.operation == "freeze":
        synth = prepare(args.work)
        output = manifest(labels(synth, args.httpx))
    elif args.operation == "measure":
        output = measure(args.work, args.httpx, args.models)
    else:
        output = resource_probe(args.httpx, args.models, args.sequential, args.variant)
    print(json.dumps(output, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
