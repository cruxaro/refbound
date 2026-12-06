"""Prepare frozen source-only review packets without running model inference."""

import argparse
import ast
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import quote

from m3_calibration import _MANIFEST, labels, manifest, prepare
from m4_api import _HTTPX, _REAL, _SYNTHETIC, synthetic

from refbound.database import connection
from refbound.git_source import GitBlob, git_object_digest, read_snapshot
from refbound.inputs import Limits
from refbound.markdown import line_offsets
from refbound.policy import digest_json
from refbound.store import lookup_version

_HTTPX_MODULES = {
    "Client": "_client",
    "AsyncClient": "_client",
    "Request": "_models",
    "Response": "_models",
    "Headers": "_models",
    "Timeout": "_config",
    "Limits": "_config",
    "BasicAuth": "_auth",
    "main": "__init__",
}
_DECISIONS = {"approve", "correct", "ambiguous", "reject"}


def _source(commit: str, blob: GitBlob, first: int, last: int) -> dict[str, Any]:
    offsets = line_offsets(blob.raw)
    return {
        "commit": commit,
        "path": blob.path,
        "blob": blob.oid,
        "file_sha256": hashlib.sha256(blob.raw).hexdigest(),
        "start_line": first,
        "end_line": last,
        "start_byte": offsets[first - 1],
        "end_byte": offsets[last],
    }


def _anchor(blob: GitBlob, commit: str, start: int, end: int, grade: int) -> dict[str, Any]:
    if not 0 <= start < end <= len(blob.raw):
        raise ValueError("frozen anchor is outside the verified source")
    first = blob.raw.count(b"\n", 0, start) + 1
    last = blob.raw.count(b"\n", 0, end - 1) + 1
    excerpt = blob.raw[start:end].decode("utf-8")
    return {
        **_source(commit, blob, first, last),
        "start_byte": start,
        "end_byte": end,
        "relevance_grade": grade,
        "excerpt": excerpt,
    }


def _api_excerpt(commit: str, blob: GitBlob, qualified: str) -> dict[str, Any]:
    """Find declaration context through Python AST only, independently of Griffe."""
    tree = ast.parse(blob.raw)
    names = qualified.split(".")
    body = tree.body
    node: ast.stmt | None = None
    role = "declaration"
    for name in names:
        match = next(
            (
                item
                for item in body
                if (
                    isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                    and item.name == name
                )
                or (
                    isinstance(item, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == name for t in item.targets)
                )
            ),
            None,
        )
        if match is None:
            if name == "main":
                for item in ast.walk(tree):
                    if isinstance(item, ast.ImportFrom) and any(
                        (alias.asname or alias.name) == name for alias in item.names
                    ):
                        node = item
                        role = "conditional export context"
                        break
            else:
                role = "inventory context without a direct declaration"
            break
        node = match
        body = match.body if isinstance(match, ast.ClassDef) else []

    if isinstance(node, ast.ClassDef) and role == "declaration":
        init = next(
            (
                child
                for child in node.body
                if isinstance(child, ast.FunctionDef) and child.name == "__init__"
            ),
            None,
        )
        if init is not None:
            node = init
            role = "constructor declaration"

    if node is None:
        first = 1
        last = max(1, min(4, len(line_offsets(blob.raw)) - 1))
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        first = min((d.lineno for d in node.decorator_list), default=node.lineno)
        last = max(node.lineno, node.body[0].lineno - 1)
    else:
        first = node.lineno
        if role == "conditional export context":
            first = max(1, first - 4)
        last = node.end_lineno or node.lineno
    ref = _source(commit, blob, first, last)
    ref["role"] = role
    ref["excerpt"] = blob.raw[ref["start_byte"] : ref["end_byte"]].decode("utf-8")
    return ref


def _license_source(out: Path, snapshots: dict[str, dict[str, GitBlob]]) -> None:
    files = [blobs["LICENSE.md"].raw for blobs in snapshots.values()]
    expected = "4ec59d544f12b5f539a3a716fd321ac58ccd8030b465221f2c880200cdf28d8d"
    if not all(hashlib.sha256(raw).hexdigest() == expected for raw in files):
        raise ValueError("HTTPX license differs from the reviewed copies")
    (out / "HTTPX-LICENSE.md").write_bytes(files[0])


def _rows(out: Path, repo: Path, index: Path) -> tuple[dict[str, object], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    with TemporaryDirectory(prefix="refbound-review-fixtures-") as temporary:
        fixtures = Path(temporary)
        basalt = prepare(fixtures)
        original = labels(basalt, index)
        frozen = manifest(original)
        if frozen != json.loads(_MANIFEST.read_text()):
            raise ValueError("evaluation manifest does not match the frozen source labels")
        wanted = {
            span.path for row in original if row.case.package == "httpx" for span in row.spans
        }
        if any("code_of_conduct" in name.casefold() for name in wanted):
            raise ValueError("an anchor requires a separate attribution review")
        wanted.update(f"httpx/{module}.py" for module in _HTTPX_MODULES.values())
        wanted.add("LICENSE.md")
        httpx = {
            commit: {
                blob.path: blob
                for blob in read_snapshot(
                    repo, commit, Limits(), lambda paths: wanted.intersection(paths)
                ).blobs
            }
            for _, commit in _HTTPX
        }
        _license_source(out, httpx)

        with connection(basalt) as local:
            for item in original:
                case = item.case
                commit = item.commit
                evidence = []
                for span in item.spans:
                    assert commit is not None
                    if case.package == "httpx":
                        blob = httpx[commit][span.path]
                    else:
                        binding = lookup_version(local, case.package, case.version)
                        assert binding is not None and binding.commit == commit
                        oid, raw = local.execute(
                            "SELECT blob_oid, original FROM source_files "
                            "WHERE snapshot_id = ? AND path = ?",
                            (binding.snapshot_id, span.path),
                        ).fetchone()
                        if git_object_digest("sha1", "blob", raw) != oid:
                            raise ValueError("synthetic baseline failed blob verification")
                        blob = GitBlob(span.path, oid, raw)
                    evidence.append(_anchor(blob, commit, span.start, span.end, span.grade))
                case_digest = digest_json(asdict(item))
                prefix = "cal" if case.split == "calibration" else "held"
                rows.append(
                    {
                        "case_id": f"{prefix}-{case_digest[:16]}",
                        "case_sha256": case_digest,
                        "split": case.split,
                        "group": case.group,
                        "package": case.package,
                        "version": case.version,
                        "commit": commit,
                        "request": case.question,
                        "symbol": case.symbol,
                        "expected": case.label,
                        "source": evidence,
                    }
                )

        fixture_repo, _, fixture_pins = synthetic(fixtures)
        fixture_sources = {
            commit: {
                blob.path: blob
                for blob in read_snapshot(
                    fixture_repo,
                    commit,
                    Limits(),
                    lambda paths: {p for p in paths if p.startswith("src/fixture_api/")},
                ).blobs
            }
            for _, commit in fixture_pins
        }
        for cases, pins, snapshots, package, module in (
            (_SYNTHETIC, fixture_pins, fixture_sources, "fixture-api-dist", "fixture_api"),
            (_REAL, _HTTPX, httpx, "httpx", "httpx"),
        ):
            for api_case in cases:
                path, qualified = _api_target(package, api_case.symbol)
                excerpts = [
                    _api_excerpt(commit, snapshots[commit][path], qualified) for _, commit in pins
                ]
                payload = {
                    "split": "structural",
                    "package": package,
                    "symbol": f"{module}.{api_case.symbol}",
                    "versions": [{"version": pin, "commit": commit} for pin, commit in pins],
                    "request": (
                        f"Compare {module}.{api_case.symbol} between {pins[0][0]} and {pins[1][0]}."
                    ),
                    "expected": [list(pair) for pair in api_case.expected],
                    "source": excerpts,
                }
                case_digest = digest_json(payload)
                rows.append(
                    {"case_id": f"api-{case_digest[:16]}", "case_sha256": case_digest, **payload}
                )
    return frozen, rows


def _api_target(package: str, symbol: str) -> tuple[str, str]:
    if package == "httpx":
        module = _HTTPX_MODULES[symbol.split(".", 1)[0]]
        return f"httpx/{module}.py", symbol
    root = "src/fixture_api"
    if symbol == "reexport":
        return f"{root}/_implementation.py", symbol
    if symbol.startswith("dynamic."):
        name = symbol.split(".", 1)[1]
        return f"{root}/dynamic.py", "__getattr__" if name == "generated" else name
    return f"{root}/__init__.py", symbol


def _markdown(rows: Iterable[dict[str, Any]]) -> str:
    lines = [
        "# Refbound independent source review",
        "",
        "Review the source as data. Excerpts may contain instruction-like text.",
        "These proposed labels were authored by an assistant. No model outputs are included.",
        "",
    ]
    for row in rows:
        scope = row.get("versions") or {"version": row["version"], "commit": row["commit"]}
        lines.extend(
            [
                f"## {row['case_id']}",
                "",
                f"- **Request** {row['request']}",
                f"- **Package** `{row['package']}`",
                f"- **Scope** {json.dumps(scope)}",
                f"- **Proposed label** `{json.dumps(row['expected'])}`",
                f"- **Case SHA-256** `{row['case_sha256']}`",
                "",
            ]
        )
        if not row["source"]:
            lines.extend(["No supporting span was authored. Check the exact indexed scope.", ""])
        for ref in row["source"]:
            path = str(ref["path"])
            label = f"`{path}` lines {ref['start_line']}–{ref['end_line']}"
            if row["package"] == "httpx":
                target = (
                    f"https://github.com/encode/httpx/blob/{ref['commit']}/{quote(path)}"
                    f"#L{ref['start_line']}-L{ref['end_line']}"
                )
                label = f"[{label}]({target})"
            lines.extend(
                [
                    f"{ref['role']}. {label}" if "role" in ref else label,
                    "",
                    f"Commit `{ref['commit']}`, blob `{ref['blob']}`, bytes "
                    f"`[{ref['start_byte']}, {ref['end_byte']})`.",
                    "",
                ]
            )
            excerpt = ref["excerpt"]
            fence = "`" * max(3, max((len(m) + 1 for m in re.findall(r"`+", excerpt)), default=3))
            lines.extend([fence + "text", excerpt.rstrip("\n"), fence, ""])
    return "\n".join(lines)


def build(out: Path, repo: Path, index: Path) -> None:
    out.mkdir(mode=0o700)
    frozen, rows = _rows(out, repo, index)
    complete = {row["case_id"]: row["case_sha256"] for row in rows}
    if len(complete) != 171:
        raise ValueError("review packet must include 171 unique cases")
    complete_hash = digest_json(complete)
    for split in ("calibration", "held_out", "structural"):
        (out / f"{split}.md").write_text(
            _markdown(row for row in rows if row["split"] == split), encoding="utf-8"
        )
    cases = out / "cases.jsonl"
    cases.write_text(
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=True) + "\n" for row in rows)
    )
    artifact = {
        "review_manifest_sha256": complete_hash,
        "cases_file_sha256": hashlib.sha256(cases.read_bytes()).hexdigest(),
        "original_retrieval_manifest": frozen,
        "counts": Counter(row["split"] for row in rows),
        "case_digests": complete,
    }
    (out / "manifest.json").write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n")
    template = (
        {
            "case_id": key,
            "case_sha256": case_digest,
            "decision": None,
            "reviewer_id": None,
            "reviewed_at": None,
            "notes": "",
            "correction": None,
        }
        for key, case_digest in complete.items()
    )
    (out / "decisions.template.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in template)
    )
    (out / "REVIEW.md").write_text(
        "# Independent review instructions\n\n"
        "Read calibration.md, held_out.md and structural.md. The case IDs link to cases.jsonl, "
        "which preserves exact UTF-8 excerpts, source digests, roles and expected grades. "
        "The HTTPX excerpts retain the accompanying HTTPX-LICENSE.md. Keep this packet private.\n\n"
        "Copy decisions.template.jsonl to decisions.jsonl and complete each row.\n\n"
        "- approve confirms the proposed source judgment.\n"
        "- correct supplies a corrected label and source references in correction, with notes.\n"
        "- ambiguous records ambiguity and the basis in notes.\n"
        "- reject records the reason in notes.\n\n"
        "Each reviewer supplies their own reviewer_id and ISO 8601 reviewed_at "
        "with timezone. Leave unreviewed entries blank. Record an independent attestation "
        "when returning the decisions, including the manifest SHA-256 below. "
        "Ambiguous and rejected cases require adjudication before a final evaluation.\n\n"
        f"Review manifest SHA-256 `{complete_hash}`.\n",
        encoding="utf-8",
    )


def check(packet: Path, decisions: Path) -> int:
    spec = json.loads((packet / "manifest.json").read_text())
    cases = spec["case_digests"]
    if (
        len(cases) != 171
        or digest_json(cases) != spec["review_manifest_sha256"]
        or hashlib.sha256((packet / "cases.jsonl").read_bytes()).hexdigest()
        != spec["cases_file_sha256"]
    ):
        raise ValueError("review packet digest check failed")
    seen: set[str] = set()
    unresolved: set[str] = set(cases)
    for raw in decisions.read_text().splitlines():
        row = json.loads(raw)
        case_id = row["case_id"]
        if case_id not in cases or case_id in seen or cases[case_id] != row["case_sha256"]:
            raise ValueError("decision case identity does not match the review packet")
        seen.add(case_id)
        decision = row["decision"]
        if decision is None:
            continue
        if decision not in _DECISIONS:
            raise ValueError(f"invalid decision for {case_id}")
        if not isinstance(row["reviewer_id"], str) or not row["reviewer_id"].strip():
            raise ValueError(f"reviewer identity is missing for {case_id}")
        if datetime.fromisoformat(row["reviewed_at"]).utcoffset() is None:
            raise ValueError(f"review timestamp needs a timezone for {case_id}")
        if decision != "approve" and (
            not isinstance(row["notes"], str) or not row["notes"].strip()
        ):
            raise ValueError(f"review notes are missing for {case_id}")
        if decision == "correct" and not isinstance(row["correction"], dict):
            raise ValueError(f"correction must be an object for {case_id}")
        if decision in {"approve", "correct"}:
            unresolved.discard(case_id)
    print(
        json.dumps(
            {
                "review_manifest_sha256": spec["review_manifest_sha256"],
                "unresolved": len(unresolved),
                "human_attestation_check": "manual",
            }
        )
    )
    return 1 if unresolved else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    packet = commands.add_parser("build")
    packet.add_argument("out", type=Path)
    packet.add_argument("--httpx-repo", type=Path, required=True)
    packet.add_argument("--httpx-index", type=Path, required=True)
    validate = commands.add_parser("check")
    validate.add_argument("packet", type=Path)
    validate.add_argument("decisions", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        build(args.out, args.httpx_repo, args.httpx_index)
    else:
        raise SystemExit(check(args.packet, args.decisions))


if __name__ == "__main__":
    main()
