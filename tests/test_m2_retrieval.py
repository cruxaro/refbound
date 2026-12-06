"""Scoped rankings, vector lifecycle and fail-closed source validation."""

import json
import math
import sqlite3
import struct
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from test_m1_store import commit, git, make_repo, synthetic_representation

from refbound.cli import main
from refbound.database import connection, initialize, transaction
from refbound.embeddings import REPRESENTATION, Embedded, ModelSettings, embedding_runtime
from refbound.inputs import InputError, Limits, RefboundError
from refbound.materialize import materialize
from refbound.model_artifacts import EMBEDDING, verify_model
from refbound.ranking import (
    Match,
    RetrievalSettings,
    lexical_query,
    query_symbols,
    symbol_score,
    weighted_rrf,
)
from refbound.retrieval import Mode, query
from refbound.store import Binding, ingest, inspect
from refbound.vectors import (
    activate_partition,
    find_representation,
    partition_knn_sql,
    validate_embedding,
)

_LEFT = Embedded(struct.pack("=2f", 0, 1), False)
_RIGHT = Embedded(struct.pack("=2f", 1, 0), False)
_FAR = Embedded(struct.pack("=2f", -1, 0), False)
_REP = synthetic_representation()


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, str, str]:
    repo = make_repo(tmp_path / "source")
    body = b"Configure the legacy timeout with model_validate and --dry-run.\r\n"
    (repo / "a.md").write_bytes(b"# Legacy usage\r\n\r\n" + body)
    (repo / "b.md").write_bytes(b"# Migration notes\r\n\r\n" + body)
    (repo / "reject.md").write_bytes(b"model_validate_json and --dry-run-all are distinct.\n")
    first = commit(repo, "version one")
    git(repo, "tag", "one")
    for p in repo.glob("*.md"):
        p.unlink()
    for i in range(6):
        lure = f"Legacy timeout configure legacy timeout configure legacy timeout configure {i}.\n"
        (repo / f"lure-{i}.md").write_text(lure)
    (repo / "shared.md").write_bytes(body)
    second = commit(repo, "version two")
    return repo, first, second


def create_index(
    path: Path, corpus: tuple[Path, str, str], order: str = "12"
) -> dict[str, Binding]:
    repo, first, second = corpus
    initialize(path)
    return {
        item: ingest(
            path, repo, "demo/project", {"1": first, "2": second}[item], "demo.pkg", item, Limits()
        )
        for item in order
    }


def _vectors(values: Sequence[bytes]) -> list[Embedded]:
    return [
        _RIGHT
        if b"Legacy timeout configure" in value
        else _LEFT
        if b"Configure the legacy timeout" in value
        else _FAR
        for value in values
    ]


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid"])
def test_adversarial_scope_before_ranking(
    tmp_path: Path, corpus: tuple[Path, str, str], mode: Mode
) -> None:
    path = tmp_path / "index.sqlite"
    scopes = create_index(path, corpus)
    first = materialize(path, "demo-pkg", "1", 3, _vectors, _REP)
    second = materialize(path, "demo-pkg", "2", 3, _vectors, _REP)
    assert first.generated == 4 and second.reused >= 1
    with connection(path) as db:
        rep_id = find_representation(db, _REP)
        assert rep_id is not None
        global_sql = partition_knn_sql(rep_id).replace(" AND snapshot_id = ?", "")
        wrong = db.execute(global_sql, (_RIGHT.vector, 3)).fetchall()
        assert len(wrong) == 3 and all(distance == 0 for _, distance in wrong)
        assert all(
            db.execute("SELECT snapshot_id FROM vector_entries WHERE id = ?", (row,)).fetchone()
            == (scopes["2"].snapshot_id,)
            for row, _ in wrong
        )
        plan = db.execute(
            "EXPLAIN QUERY PLAN " + partition_knn_sql(rep_id),
            (_RIGHT.vector, 3, scopes["1"].snapshot_id),
        ).fetchall()
        global_plan = db.execute("EXPLAIN QUERY PLAN " + global_sql, (_RIGHT.vector, 3)).fetchall()
        assert "VIRTUAL TABLE INDEX" in plan[0][3] and plan != global_plan
        ranked = db.execute(
            """
            SELECT snapshot_id FROM occurrence_fts WHERE occurrence_fts MATCH ?
            ORDER BY bm25(occurrence_fts) LIMIT 3
            """,
            (lexical_query("legacy timeout configure"),),
        ).fetchall()
        assert ranked == [(scopes["2"].snapshot_id,)] * 3

    assert mode in ("hybrid", "bm25", "dense")
    result = query(
        path,
        "DEMO_PKG",
        "legacy timeout configure",
        pin="1.0",
        mode=mode,
        settings=RetrievalSettings(candidate_limit=1, result_limit=1),
        embed_query=lambda _: _RIGHT,
        representation=_REP,
    )
    assert result.scope == scopes["1"]
    assert result.verdict == "RANKED_CANDIDATES" and result.sufficiency == "not_assessed"
    assert result.evidence and all(evidence.scope == scopes["1"] for evidence in result.evidence)
    if mode != "dense":
        citation = result.evidence[0]
        assert citation.occurrence_count == 2
        assert {item.source_path for item in citation.occurrences} == {"a.md", "b.md"}
        assert all(
            item.quote.endswith("\r\n") and item.end_byte > item.start_byte
            for item in citation.occurrences
        )
    else:
        assert result.evidence[0].components["dense"].score == pytest.approx(math.sqrt(2))


def test_exact_boundaries_lexical_safety_and_rrf() -> None:
    symbols = query_symbols(
        "Call Pkg.model_validate(), load camelCase and --dry-run", "TIMEOUT_ERR"
    )
    assert symbols == frozenset({"Pkg.model_validate", "camelCase", "--dry-run", "TIMEOUT_ERR"})
    assert not symbol_score(
        "Other.model_validate_json --dry-run-all camelCaseOther TIMEOUT_ERR2", symbols
    )
    assert symbol_score("Pkg.model_validate, --dry-run; camelCase: TIMEOUT_ERR", symbols) == 8
    assert symbol_score("pkg.model_validate", frozenset({"model_validate"})) == 1
    assert lexical_query('"safe phrase" OR NEAR(*) text:secret') == (
        '"safe phrase" OR "OR" OR "NEAR" OR "text" OR "secret"'
    )
    result = weighted_rrf(
        {"bm25": [Match("b", -5), Match("b", -4), Match("a", -2)], "dense": [Match("a", 1)]},
        {"bm25": 1, "dense": 1},
        60,
    )
    assert [entry.chunk for entry in result] == ["a", "b"]
    assert result[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert result[0].components["bm25"].rank == 2


def test_stable_ranks_and_multiple_repositories(
    tmp_path: Path, corpus: tuple[Path, str, str]
) -> None:
    outcomes = []
    for i, order in enumerate(("12", "21")):
        path = tmp_path / f"{i}.sqlite"
        create_index(path, corpus, order)
        repo, first, _ = corpus
        fork = ingest(path, repo, "demo/fork", first, "other-pkg", "1", Limits())
        for ver in order:
            materialize(path, "demo-pkg", ver, 3, _vectors, _REP)
        state = materialize(path, "other-pkg", "1", 3, _vectors, _REP)
        assert state.generated == 0 and state.scope == fork
        result = query(
            path,
            "demo-pkg",
            "model_validate",
            pin="1",
            symbol="--dry-run",
            embed_query=lambda _: _RIGHT,
            representation=_REP,
        )
        outcomes.append([(x.candidate_id, x.components, x.occurrences) for x in result.evidence])
        symbol_results = [item for item in result.evidence if "symbol" in item.components]
        assert symbol_results
        assert all("model_validate_json" not in x.occurrences[0].quote for x in symbol_results)
        assert all(x.scope.repository == "demo/project" for x in result.evidence)
    assert outcomes[0] == outcomes[1]


def test_dense_cutoff_tie_exhaustion(tmp_path: Path, corpus: tuple[Path, str, str]) -> None:
    path = tmp_path / "ties.sqlite"
    create_index(path, corpus)
    materialize(path, "demo-pkg", "2", 3, _vectors, _REP)
    result = query(
        path,
        "demo-pkg",
        "legacy timeout",
        pin="2",
        mode="dense",
        settings=RetrievalSettings(candidate_limit=1, tie_budget=1),
        embed_query=lambda _: _RIGHT,
        representation=_REP,
    )
    assert not result.evidence and result.diagnostics[0].code == "DENSE_CUTOFF_TIE"
    resolved = query(
        path,
        "demo-pkg",
        "legacy timeout",
        pin="2",
        mode="dense",
        settings=RetrievalSettings(candidate_limit=1, tie_budget=8),
        embed_query=lambda _: _RIGHT,
        representation=_REP,
    )
    assert len(resolved.evidence) == 1
    with connection(path) as db:
        expected = db.execute(
            """
            SELECT min(sha256) FROM chunks
            WHERE cast(original AS TEXT) GLOB 'Legacy timeout configure*'
            """
        ).fetchone()[0]
    assert resolved.evidence[0].candidate_id == expected


def test_resume_and_readers_only_see_complete_coverage(
    tmp_path: Path, corpus: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from refbound import materialize as builder

    path = tmp_path / "resume.sqlite"
    scopes = create_index(path, corpus)
    materialize(path, "demo-pkg", "2", 1, _vectors, _REP)
    attempts = 0

    def interrupt(values: Sequence[bytes]) -> list[Embedded]:
        nonlocal attempts
        attempts += 1
        with connection(path, "rw") as writer, transaction(writer, write=True):
            assert writer.in_transaction
        if attempts == 2:
            raise KeyboardInterrupt
        return _vectors(values)

    with pytest.raises(KeyboardInterrupt):
        materialize(path, "demo-pkg", "1", 1, interrupt, _REP)
    stale = query(path, "demo-pkg", "legacy", pin="1", representation=_REP)
    assert stale.diagnostics[0].code == "VECTOR_COVERAGE_MISSING" and not stale.evidence
    assert query(path, "demo-pkg", "legacy", pin="1", mode="bm25").evidence
    with connection(path) as db:
        before = inspect(db)
        assert before.vector_partitions == 1

    def interrupted_callback(db: sqlite3.Connection, representation: int, snapshot: int) -> None:
        activate_partition(db, representation, snapshot)
        with connection(path) as reader:
            assert reader.execute(
                "SELECT snapshot_id FROM vector_coverage ORDER BY snapshot_id"
            ).fetchall() == [(scopes["2"].snapshot_id,)]
        raise RuntimeError("publication interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(builder, "activate_partition", interrupted_callback)
        with pytest.raises(RuntimeError, match="interrupted"):
            materialize(path, "demo-pkg", "1", 2, _vectors, _REP)
    with connection(path) as db:
        after = inspect(db)
        assert after.vector_partitions == before.vector_partitions == 1
        assert after.embeddings > before.embeddings
    ready = materialize(path, "demo-pkg", "1", 2, _vectors, _REP)
    assert ready.generated == 0 and ready.reused == ready.chunks
    assert query(
        path, "demo-pkg", "legacy", pin="1", embed_query=lambda _: _RIGHT, representation=_REP
    ).evidence


@pytest.mark.parametrize(
    "invalid", ["scope", "span", "source", "mapping", "orphan", "representation", "fts"]
)
def test_invalid_inputs_fail_closed(
    tmp_path: Path, corpus: tuple[Path, str, str], invalid: str
) -> None:
    path = tmp_path / "invalid.sqlite"
    scopes = create_index(path, corpus)
    materialize(path, "demo-pkg", "1", 3, _vectors, _REP)
    representation = _REP
    mode: Mode = "hybrid"
    with connection(path, "rw") as db, transaction(db, write=True):
        rep = find_representation(db, _REP)
        if invalid == "scope":
            # A mismatch cannot join to the requested binding even with identical chunk bytes.
            db.execute("DELETE FROM version_bindings WHERE version = '1'")
        elif invalid == "span":
            db.execute(
                "UPDATE occurrences SET end_byte = end_byte - 1 WHERE snapshot_id = ?",
                (scopes["1"].snapshot_id,),
            )
        elif invalid == "source":
            db.execute(
                "UPDATE source_files SET original = ? WHERE snapshot_id = ? AND path = 'a.md'",
                (b"corrupt bytes", scopes["1"].snapshot_id),
            )
        elif invalid == "mapping":
            db.execute("UPDATE vector_entries SET snapshot_id = ?", (scopes["2"].snapshot_id,))
        elif invalid == "orphan":
            db.execute(
                f"INSERT INTO vec_r_{rep}(rowid, embedding, snapshot_id) VALUES (999, ?, ?)",
                (_LEFT.vector, scopes["1"].snapshot_id),
            )
        elif invalid == "fts":
            mode = "bm25"
            db.execute("UPDATE occurrence_fts SET snapshot_id = 999")
        else:
            representation = replace(_REP, query_prefix="incompatible")
    result = query(
        path,
        "demo-pkg",
        "legacy",
        pin="1",
        mode=mode,
        embed_query=lambda _: _LEFT,
        representation=representation,
    )
    assert not result.evidence
    assert (
        result.diagnostics[0].code
        == {
            "scope": "SNAPSHOT_UNAVAILABLE",
            "span": "PROVENANCE_INVALID",
            "source": "PROVENANCE_INVALID",
            "mapping": "VECTOR_INDEX_INVALID",
            "orphan": "VECTOR_INDEX_INVALID",
            "representation": "VECTOR_COVERAGE_MISSING",
            "fts": "FTS_MEMBERSHIP_INVALID",
        }[invalid]
    )


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        struct.pack("=2f", float("nan"), 1),
        struct.pack("=2f", float("inf"), 1),
        struct.pack("=2f", 0, 0),
    ],
)
def test_invalid_embedding_validation(payload: bytes) -> None:
    with pytest.raises(RefboundError, match="embedding"):
        validate_embedding(_REP, payload)


def test_missing_corrupt_and_unsafe_artifacts(tmp_path: Path) -> None:
    settings = ModelSettings(tmp_path)
    with (
        embedding_runtime(settings) as runtime,
        pytest.raises(RefboundError, match="provision-model"),
    ):
        runtime.embed([b"sample"])
    settings.directory.mkdir()
    artifact = EMBEDDING.files[0]
    instance = settings.directory / artifact.path
    with instance.open("wb") as handle:
        handle.truncate(artifact.size)
    with pytest.raises(RefboundError, match="SHA-256 mismatch"):
        verify_model(EMBEDDING, settings.directory)
    instance.unlink()
    (settings.directory / ".unexpected").touch()
    with pytest.raises(RefboundError, match="unexpected file"):
        verify_model(EMBEDDING, settings.directory)
    assert REPRESENTATION.dimensions == 384 and REPRESENTATION.metric == "cosine"


def test_cli_config_and_lazy_lexical_offline(
    tmp_path: Path,
    corpus: tuple[Path, str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "cli.sqlite"
    create_index(path, corpus)
    config = tmp_path / "refbound.toml"
    config.write_text(
        '[index]\npath = "cli.sqlite"\n[model]\nroot = "missing"\nbatch_size = 3\n'
        "[retrieval]\ncandidate_limit = 2\n"
    )
    args = ["--config", str(config), "query", "demo-pkg", '"legacy timeout" OR model_validate']

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("lexical retrieval used a network or model operation")

    monkeypatch.setattr("refbound.embeddings.Embedder._load", forbidden)
    monkeypatch.setattr("socket.socket", forbidden)
    assert main([*args, "--version", "1", "--mode", "bm25"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["evidence"] and parsed["channel_counts"]["bm25"] <= 2
    assert main([*args, "--version", "88", "--mode", "bm25"]) == 0
    assert json.loads(capsys.readouterr().out)["diagnostics"][0]["code"] == "SNAPSHOT_UNAVAILABLE"
    assert main([*args, "--version", "1"]) == 1
    assert (
        json.loads(capsys.readouterr().out)["diagnostics"][0]["code"] == "VECTOR_COVERAGE_MISSING"
    )
    assert main([*args, "--version", "wrong"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "VERSION_UNAVAILABLE"
    config.write_text("[retrieval]\ncandidate_limit = true\n")
    assert main([*args, "--version", "1", "--mode", "bm25"]) == 2
    assert "candidate_limit" in capsys.readouterr().err


def test_limits() -> None:
    with pytest.raises(InputError, match="32 words"):
        lexical_query("one " * 33)
    with pytest.raises(InputError, match="identifier"):
        query_symbols("", "name*")
    with pytest.raises(InputError, match="4096 bytes"):
        query(Path("unused.sqlite"), "demo", "a" * 4097, mode="bm25")


@pytest.mark.parametrize(("shape", "dtype"), [((384,), "float64"), ((1, 384), "float32")])
def test_runtime_rejects_unexpected_vector_dtype_or_shape(
    monkeypatch: pytest.MonkeyPatch, shape: tuple[int, ...], dtype: str
) -> None:
    from types import SimpleNamespace

    def fake_load(*args: object) -> tuple[object, object]:
        tokenizer = SimpleNamespace(encode_batch=lambda texts: [SimpleNamespace(ids=[1, 2])])
        vector = SimpleNamespace(shape=shape, dtype=SimpleNamespace(name=dtype))
        model = SimpleNamespace(embed=lambda texts, batch_size: iter([vector]))
        return model, tokenizer

    monkeypatch.setattr("refbound.embeddings.Embedder._load", fake_load)
    with (
        embedding_runtime(ModelSettings()) as runtime,
        pytest.raises(RefboundError, match="incompatible vector dimensions or dtype"),
    ):
        runtime.embed([b"example"])
