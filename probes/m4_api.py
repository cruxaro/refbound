"""Source-grounded, handwritten benchmark for M4 structural compatibility."""

import argparse
import json
import math
import os
import resource
import sqlite3
import statistics
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter

from refbound.api_compare import compare
from refbound.api_store import build_api, verify_api_citation
from refbound.database import initialize
from refbound.inputs import Limits
from refbound.store import ingest

_HTTPX = (
    ("0.27.2", "609df7ecc0f7cb10a1c998aa9c269bba77337c5f"),
    ("0.28.1", "26d48e0634e6ee9cdc0533996db289ce4b430177"),
)
_BASE = """
from ._implementation import reexport
from typing_extensions import deprecated

def stable(value: int = 1) -> str:
    return str(value)

def disappears():
    return None

def shape():
    return 0

def forced(value=1):
    return value

def need_added(x):
    return x

def optional_keyword(x):
    return x

def optional_tail(x):
    return x

def removed_named(a, *, old=None):
    return a

def removed_captured(a, *, old=None, **kwargs):
    return a

def removed_star(a, *args):
    return a

def removed_keywords(a, **kwargs):
    return a

def narrow(x):
    return x

def keyword_only(x):
    return x

def widen(x, /):
    return x

def moved(a, b):
    return a, b

def inserted(a=0, b=0):
    return a, b

def new_default(value=1):
    return value

def annotated(value: int) -> bool:
    return bool(value)

def legacy():
    return None

class Widget:
    def __init__(self, key, *, worker=1):
        self.key = key

    def action(self, count=1):
        return count

    @property
    def value(self) -> int:
        return 3

def _private(value):
    return value
"""
_TARGET = """
from ._implementation import reexport
from typing_extensions import deprecated

def stable(value: int = 1) -> str:
    return str(value)

def introduced():
    return None

shape = 0

def forced(value):
    return value

def need_added(x, y):
    return x

def optional_keyword(x, *, debug=False):
    return x

def optional_tail(x, suffix=0):
    return x

def removed_named(a):
    return a

def removed_captured(a, **kwargs):
    return a

def removed_star(a):
    return a

def removed_keywords(a):
    return a

def narrow(x, /):
    return x

def keyword_only(*, x):
    return x

def widen(x):
    return x

def moved(b, a):
    return a, b

def inserted(extra=0, a=0, b=0):
    return a, b

def new_default(value=2):
    return value

def annotated(value: str) -> str:
    return value

@deprecated("Use introduced.")
def legacy():
    return None

class Widget:
    def __init__(self, key, *, worker):
        self.key = key

    def action(self, count=1, *, log=False):
        return count

    @property
    def value(self) -> int:
        return 3

def _private(value):
    return value
"""


@dataclass(frozen=True)
class Case:
    symbol: str
    expected: tuple[tuple[str, str], ...]


def case(symbol: str, *expected: tuple[str, str]) -> Case:
    return Case(symbol, expected or (("UNCHANGED", "NON_BREAKING"),))


_SYNTHETIC = (
    case("stable"),
    case("disappears", ("SYMBOL_REMOVED", "BREAKING")),
    case("introduced", ("SYMBOL_ADDED", "NON_BREAKING")),
    case("shape", ("SYMBOL_KIND_CHANGED", "POTENTIALLY_BREAKING")),
    case("forced", ("PARAMETER_REQUIRED", "BREAKING")),
    case("need_added", ("PARAMETER_ADDED", "BREAKING")),
    case("optional_keyword", ("PARAMETER_ADDED", "NON_BREAKING")),
    case("optional_tail", ("PARAMETER_ADDED", "NON_BREAKING")),
    case("removed_named", ("PARAMETER_REMOVED", "BREAKING")),
    case("removed_captured", ("PARAMETER_REMOVED", "POTENTIALLY_BREAKING")),
    case("removed_star", ("PARAMETER_REMOVED", "BREAKING")),
    case("removed_keywords", ("PARAMETER_REMOVED", "BREAKING")),
    case("narrow", ("PARAMETER_KIND_CHANGED", "BREAKING")),
    case("keyword_only", ("PARAMETER_KIND_CHANGED", "BREAKING")),
    case("widen", ("PARAMETER_KIND_CHANGED", "NON_BREAKING")),
    case(
        "moved",
        ("PARAMETER_ORDER_CHANGED", "POTENTIALLY_BREAKING"),
        ("PARAMETER_ORDER_CHANGED", "POTENTIALLY_BREAKING"),
    ),
    case(
        "inserted",
        ("PARAMETER_ADDED", "POTENTIALLY_BREAKING"),
        ("PARAMETER_ORDER_CHANGED", "POTENTIALLY_BREAKING"),
        ("PARAMETER_ORDER_CHANGED", "POTENTIALLY_BREAKING"),
    ),
    case("new_default", ("DEFAULT_CHANGED", "POTENTIALLY_BREAKING")),
    case(
        "annotated",
        ("ANNOTATION_CHANGED", "POTENTIALLY_BREAKING"),
        ("ANNOTATION_CHANGED", "POTENTIALLY_BREAKING"),
    ),
    case("legacy", ("DEPRECATED", "POTENTIALLY_BREAKING")),
    case("reexport"),
    case("Widget", ("PARAMETER_REQUIRED", "BREAKING")),
    case("Widget.__init__", ("PARAMETER_REQUIRED", "BREAKING")),
    case("Widget.action", ("PARAMETER_ADDED", "NON_BREAKING")),
    case("Widget.value"),
    case("_private"),
    case("dynamic.guarded", ("UNKNOWN", "UNKNOWN")),
    case("dynamic.generated", ("UNKNOWN", "UNKNOWN")),
)
_CLIENT_CHANGES = (
    ("PARAMETER_REMOVED", "BREAKING"),
    ("PARAMETER_REMOVED", "BREAKING"),
    ("ANNOTATION_CHANGED", "POTENTIALLY_BREAKING"),
)
_REAL = (
    case("Client", *_CLIENT_CHANGES),
    case("AsyncClient", *_CLIENT_CHANGES),
    case("Client.__init__", *_CLIENT_CHANGES),
    case("AsyncClient.__init__", *_CLIENT_CHANGES),
    case("Request", ("ANNOTATION_CHANGED", "POTENTIALLY_BREAKING")),
    case("Timeout"),
    case("Limits"),
    case("BasicAuth"),
    case("Headers.get"),
    case("Response.json"),
    case("Client.close"),
    case("AsyncClient.aclose"),
    case("main", ("UNKNOWN", "UNKNOWN")),
    case("Client.unobserved_inherited_member", ("UNKNOWN", "UNKNOWN")),
)


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.defpath,
        "LC_ALL": "C",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Synthetic",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Synthetic",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": "2020-01-01T00:00:00+00:00",
        "GIT_COMMITTER_DATE": "2020-01-01T00:00:00+00:00",
    }
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout.strip()


def synthetic(root: Path) -> tuple[Path, Path, tuple[tuple[str, str], ...]]:
    repo = root / "synthetic"
    repo.mkdir()
    _git(repo, "init", "-q", "--initial-branch=main")
    package = repo / "src" / "fixture_api"
    package.mkdir(parents=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "fixture-api-dist"\n')
    (repo / "README.md").write_text("# Fixture\n\nCompatibility notes.\n")
    (package / "_implementation.py").write_text("def reexport(arg: int = 5):\n    return arg\n")
    (package / "dynamic.py").write_text(
        "if option:\n    def guarded(): return 1\ndef __getattr__(name):\n    return lookup(name)\n"
    )
    db = root / "synthetic.sqlite"
    initialize(db)
    keys = []
    for version, content in (("1", _BASE), ("2", _TARGET)):
        (package / "__init__.py").write_text(content)
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", version)
        commit = _git(repo, "rev-parse", "HEAD")
        ingest(db, repo, "fixture/api", commit, "fixture-api-dist", version, Limits())
        keys.append((version, commit))
    return repo, db, tuple(keys)


def _copy(source: Path, target: Path) -> None:
    with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as old:
        with sqlite3.connect(target) as new:
            old.backup(new)


def measure(
    path: Path,
    repo: Path,
    distribution: str,
    module: str,
    pins: tuple[tuple[str, str], ...],
    cases: tuple[Case, ...],
) -> dict[str, object]:
    initial_size = path.stat().st_size
    builds = []
    for version, commit in pins:
        start = perf_counter()
        inventory = build_api(path, distribution, version, repo, module)
        elapsed = perf_counter() - start
        assert inventory.scope.commit == commit
        builds.append(
            {
                "version": version,
                "commit": commit,
                "files": inventory.inventory.files,
                "symbols": inventory.inventory.symbols,
                "completeness": inventory.completeness,
                "issues": sorted({issue.code for issue in inventory.inventory.issues}),
                "build_ms": 1000 * elapsed,
            }
        )
    metrics = {
        "cases": len(cases),
        "correct": 0,
        "false_breaking": 0,
        "missed_breaking": 0,
        "false_removal": 0,
        "unknown": 0,
        "exact_version": 0,
        "citation_valid": 0,
        "citations": 0,
        "expected_changes": 0,
        "detected_changes": 0,
    }
    timings = []
    errors = []
    for row in cases:
        symbol = f"{module}.{row.symbol}"
        start = perf_counter()
        report = compare(path, distribution, pins[0][0], pins[1][0], symbol)
        timings.append((perf_counter() - start) * 1000)
        actual = sorted((change.label, change.impact) for change in report.changes)
        expected = sorted(row.expected)
        metrics["correct"] += actual == expected
        metrics["unknown"] += any(label == "UNKNOWN" for label, _ in actual)
        metrics["expected_changes"] += len(expected)
        metrics["detected_changes"] += sum(
            min(actual.count(x), expected.count(x)) for x in set(expected)
        )
        metrics["false_removal"] += max(
            0,
            sum(label == "SYMBOL_REMOVED" for label, _ in actual)
            - sum(label == "SYMBOL_REMOVED" for label, _ in expected),
        )
        for label in {label for label, _ in actual + expected}:
            difference = actual.count((label, "BREAKING")) - expected.count((label, "BREAKING"))
            metrics["false_breaking"] += max(0, difference)
            metrics["missed_breaking"] += max(0, -difference)
        if actual != expected:
            errors.append(
                {
                    "symbol": symbol,
                    "expected": expected,
                    "actual": actual,
                    "diagnostics": [
                        asdict(d) for d in (*report.before.diagnostics, *report.after.diagnostics)
                    ],
                }
            )
        for side, (version, commit) in zip((report.before, report.after), pins, strict=True):
            metrics["exact_version"] += side.scope is not None and (
                side.scope.version,
                side.scope.commit,
            ) == (version, commit)
            for citation in side.evidence:
                metrics["citations"] += 1
                observed = verify_api_citation(
                    path, distribution, version, citation.reference, citation.quote
                )
                metrics["citation_valid"] += observed == citation
    return {
        **metrics,
        "builds": builds,
        "mismatches": errors,
        "p50_ms": statistics.median(timings),
        "p95_ms": sorted(timings)[math.ceil(len(timings) * 0.95) - 1],
        "database_growth_bytes": path.stat().st_size - initial_size,
        "parent_maxrss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "child_maxrss": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--httpx-index", type=Path)
    parser.add_argument("--httpx-repo", type=Path)
    args = parser.parse_args()
    repo, index, pins = synthetic(args.work)
    results = {
        "synthetic": measure(index, repo, "fixture-api-dist", "fixture_api", pins, _SYNTHETIC)
    }
    if args.httpx_index and args.httpx_repo:
        target = args.work / "httpx.sqlite"
        _copy(args.httpx_index, target)
        results["httpx"] = measure(target, args.httpx_repo, "httpx", "httpx", _HTTPX, _REAL)
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
