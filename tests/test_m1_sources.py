"""Source coordinates, Git safety and CLI tests with generated data."""

import json
import sqlite3
import subprocess
import sys
import zlib
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from test_m1_store import commit, git, make_repo

from refbound.cli import main
from refbound.database import connection, initialize, transaction
from refbound.git_source import _run_git, prepare_snapshot
from refbound.inputs import InputError, Limits, RefboundError, repository_key
from refbound.markdown import parse_document
from refbound.store import inspect


def test_byte_spans_and_hierarchy(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source")
    body = (
        "Prelude café\r\n\r\n# Repeat\r\n\r\n"
        "## Nested\r\n\r\n"
        "- 東京\r\n  - inner\r\n\r\n"
        "| A | B |\r\n| --- | --- |\r\n| café | 東京 |\r\n\r\n"
        "```py\r\nprint('λ')\r\n# not a heading\r\n```\r\n\r\n"
        "# Repeat\r\n\r\n## Nested\r\n\r\nLast line"
    ).encode()
    (repo / "日本語.md").write_bytes(body)
    (repo / "empty.md").write_bytes(b"")
    first = commit(repo, "sources")
    (repo / "日本語.md").write_text("UNCOMMITTED", encoding="utf-8")
    prepared = prepare_snapshot(repo, first, Limits())
    assert len(prepared.documents) == 2
    empty, doc = prepared.documents
    assert empty.path == "empty.md" and not empty.chunks and not empty.headings
    assert doc.raw == body
    assert [heading.title for heading in doc.headings] == ["Repeat", "Nested", "Repeat", "Nested"]
    assert [heading.parent for heading in doc.headings] == [None, 0, None, 2]
    assert prepared == prepare_snapshot(repo, first, Limits())
    raw_lines = body.splitlines(keepends=True)
    quotes = []
    for chunk in doc.chunks:
        quote = body[chunk.start_byte : chunk.end_byte]
        assert quote == b"".join(raw_lines[chunk.start_line - 1 : chunk.end_line])
        assert chunk.sha256 == sha256(quote).hexdigest()
        assert "\r" not in chunk.text
        quotes.append(quote)
    assert sum(b"```" in quote for quote in quotes) == 1
    merged = next(quote for quote in quotes if b"```" in quote)
    assert b"```py\r\nprint('\xce\xbb')\r\n# not a heading\r\n```\r\n" in merged
    assert "| café | 東京 |\r\n".encode() in merged
    assert "- 東京\r\n  - inner\r\n".encode() in merged
    assert quotes[-1] == b"Last line"


def test_malformed_and_oversized_markdown() -> None:
    limits = Limits(file_bytes=128, target_chunk_bytes=4, chunk_bytes=24)
    raw = b"```\rno closing fence\r"
    doc = parse_document("open.md", "", raw, limits, 3)
    assert len(doc.chunks) == 1
    assert doc.chunks[0].end_byte == len(raw)
    assert doc.chunks[0].end_line == 2
    for data, message in (
        (b"```\n" + b"x" * 25 + b"\n```\n", "indivisible block"),
        (b"x" * 25, "indivisible block"),
        (b"x" * 129, "file limit"),
        (b"\x80", "valid UTF-8"),
        (b"first\0second", "NUL"),
        (b"one\n\ntwo\n", "chunk limit"),
    ):
        with pytest.raises(RefboundError, match=message):
            parse_document("bad.md", "", data, limits, 1)


@pytest.mark.parametrize(
    "unsafe_name",
    [
        "../doc.md",
        ".hidden/../../doc.md",
        "refs/tags/../doc",
        "--all",
        "HEAD^",
        "HEAD:doc.md",
        "@{1}",
        "one..two",
    ],
)
def test_rejects_revision_expressions_and_options(tmp_path: Path, unsafe_name: str) -> None:
    repo = make_repo(tmp_path / "source")
    with pytest.raises(InputError, match="use HEAD"):
        prepare_snapshot(repo, unsafe_name, Limits())


def test_packed_tags_unambiguous_and_sha256(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source", sha256=True)
    (repo / "doc.md").write_bytes(b"Committed\n")
    full = commit(repo, "fixture")
    git(repo, "tag", "-a", "-m", "fixture", "v1")
    git(repo, "branch", "v1")
    git(repo, "pack-refs", "--all")
    git(repo, "gc", "--prune=now")
    assert len(full) == 64
    with pytest.raises(RefboundError, match="ambiguous"):
        prepare_snapshot(repo, "v1", Limits())
    with pytest.raises(RefboundError, match="not found"):
        prepare_snapshot(repo, "v1-typo", Limits())
    with pytest.raises(RefboundError, match="not found"):
        prepare_snapshot(repo, full[:12], Limits())
    assert prepare_snapshot(repo, "refs/tags/v1", Limits()).commit == full
    assert prepare_snapshot(repo, "refs/heads/v1", Limits()).commit == full
    assert prepare_snapshot(repo, "HEAD", Limits()).commit == full
    assert prepare_snapshot(repo, full, Limits()).documents[0].raw == b"Committed\n"


@pytest.mark.parametrize("entry", ["symlink", "control-path", "backslash-path", "submodule"])
def test_refuses_unsafe_git_tree_entries(tmp_path: Path, entry: str) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "ok.md").write_text("synthetic", encoding="utf-8")
    first = commit(repo, "regular")
    if entry == "submodule":
        git(repo, "update-index", "--add", "--cacheinfo", f"160000,{first},nested")
        git(repo, "commit", "-qm", "gitlink")
    else:
        if entry == "symlink":
            (repo / "link.md").symlink_to("../outside.md")
        else:
            name = "unsafe\nname.md" if entry == "control-path" else "unsafe\\name.md"
            (repo / name).write_bytes(b"invalid path")
        commit(repo, "unsafe entry")
    with pytest.raises(RefboundError, match="unsupported Git tree|unsafe or duplicate Git path"):
        prepare_snapshot(repo, "HEAD", Limits())


def test_ignores_source_git_config_environment_and_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = make_repo(tmp_path / "source")
    tracked = repo / "doc.md"
    tracked.write_bytes(b"From commit\n")
    first = commit(repo, "safe")
    tracked.unlink()
    tracked.symlink_to("../outside")
    (repo / ".gitattributes").write_text("*.md filter=unsafe\n", encoding="utf-8")
    git(repo, "config", "filter.unsafe.smudge", "false")
    git(repo, "config", "core.fsmonitor", "false")
    git(repo, "config", "include.path", "intentionally-missing-path")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "extensions.objectformat")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "sha256")
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("GIT_DIR", str(tmp_path))
    snap = prepare_snapshot(repo, "HEAD", Limits())
    assert snap.commit == first and snap.documents[0].raw == b"From commit\n"
    assert tracked.is_symlink()


def test_refuses_unsafe_git_metadata_and_objects(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "doc.md").write_bytes(b"Fixture\n")
    commit(repo, "fixture")
    info = repo / ".git" / "objects" / "info"
    alternate = info / "alternates"
    alternate.write_text(str(tmp_path) + "\n")
    with pytest.raises(RefboundError, match="alternates"):
        prepare_snapshot(repo, "HEAD", Limits())
    alternate.unlink()
    branch = repo / ".git" / "refs" / "heads" / "main"
    value = branch.read_bytes()
    branch.unlink()
    outside = tmp_path / "oid"
    outside.write_bytes(value)
    branch.symlink_to(outside)
    with pytest.raises(RefboundError, match="unsafe Git metadata file"):
        prepare_snapshot(repo, "HEAD", Limits())


def test_rejects_tampered_git_tree_digest(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "doc.md").write_bytes(b"Fixture\n")
    first = commit(repo, "fixture")
    tree = git(repo, "rev-parse", first + "^{tree}")
    tree_path = repo / ".git" / "objects" / tree[:2] / tree[2:]
    prior = zlib.decompress(tree_path.read_bytes())
    tree_path.chmod(0o600)
    tree_path.write_bytes(zlib.compress(prior.replace(b"doc.md", b"bad.md")))
    with pytest.raises(RefboundError, match="invalid Git tree object digest|hash mismatch"):
        prepare_snapshot(repo, first, Limits())


def test_resource_limits_and_no_partial_publication(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "a.md").write_bytes(b"# Title\n\nBody\n")
    (repo / "b.md").write_bytes(b"Another body\n")
    commit(repo, "two files")
    controls = (
        (replace(Limits(), file_bytes=5), "file limit"),
        (replace(Limits(), snapshot_bytes=15), "source limit"),
        (replace(Limits(), files=1), "file limit"),
        (replace(Limits(), chunks=2), "chunk limit"),
    )
    for limits, message in controls:
        with pytest.raises(RefboundError, match=message):
            prepare_snapshot(repo, "HEAD", limits)
    fake = tmp_path / "bounded-child"
    fake.write_text(
        f"#!{sys.executable}\nimport os, sys, time\n"
        "if sys.argv[-1] == 'timeout': time.sleep(5)\n"
        "os.write(2 if sys.argv[-1] == 'stderr' else 1, b'x' * 9000)\n",
        encoding="utf-8",
    )
    fake.chmod(0o700)
    for command in ("stdout", "stderr", "timeout"):
        with pytest.raises(RefboundError, match="output limit|timed out"):
            _run_git(str(fake), tmp_path, (command,), 0.5, 32)


@pytest.mark.parametrize("value", ["../../escape", "one/two/three", "Uppercase/repo", "one/-repo"])
def test_repository_identifier_validation(value: str) -> None:
    with pytest.raises(InputError, match="namespace/name"):
        repository_key(value)


def test_cli_configuration_and_deterministic_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "z.md").write_bytes(b"Z\n")
    (repo / "A.MD").write_bytes(b"A\n")
    oid = commit(repo, "fixture")
    config = tmp_path / "verify.toml"
    config.write_text('[index]\npath = "index.sqlite"\n\n[limits]\nfiles = 2\n')
    options = ["--config", str(config)]
    path = tmp_path / "index.sqlite"
    assert main([*options, "list"]) == 1
    assert "run init" in capsys.readouterr().err
    assert main([*options, "init"]) == 0
    assert json.loads(capsys.readouterr().out) == {"journal_mode": "wal", "schema_version": 1}

    command = [
        *options,
        "ingest",
        "--repo",
        str(repo),
        "--repository",
        "fixture/docs",
        "--ref",
        "HEAD",
        "--package",
        "Example_Pkg",
        "--version",
        "1.0",
    ]
    assert main(command) == 0
    first = capsys.readouterr().out
    assert main(command) == 0 and capsys.readouterr().out == first
    assert json.loads(first)["commit"] == oid
    assert main([*options, "list"]) == 0
    listed = capsys.readouterr().out
    assert main([*options, "list"]) == 0 and capsys.readouterr().out == listed
    assert main([*options, "inspect"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["integrity"] == "ok" and output["snapshots"][0]["files"] == 2
    with connection(path) as db:
        assert db.execute("SELECT path FROM source_files ORDER BY id").fetchall() == [
            ("A.MD",),
            ("z.md",),
        ]

    assert main([*command[:-1], ">=1"]) == 2
    assert "exact PEP 440" in capsys.readouterr().err
    config.write_text("[limits]\nfiles = 2001\n")
    assert main([*options, "inspect"]) == 2
    assert "from 1 to 2000" in capsys.readouterr().err
    assert main(["--db", str(path), "inspect"]) == 0
    assert capsys.readouterr().out
    result = subprocess.run(
        [sys.executable, "-m", "refbound", "--db", str(path), "list"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    assert result.stdout == listed


def test_corrupt_source_is_rejected(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "source")
    (repo / "doc.md").write_bytes(b"A\n")
    commit(repo, "fixture")
    path = tmp_path / "index.sqlite"
    initialize(path)
    assert (
        main(
            [
                "--db",
                str(path),
                "ingest",
                "--repo",
                str(repo),
                "--repository",
                "fixture/docs",
                "--ref",
                "HEAD",
                "--package",
                "fixture",
                "--version",
                "1",
            ]
        )
        == 0
    )
    with connection(path, "rw") as db, transaction(db, write=True):
        db.execute("UPDATE source_files SET original = ?", (b"Z\n",))
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute("UPDATE occurrences SET start_byte = -1")
    with connection(path) as db, pytest.raises(RefboundError, match="source digest"):
        inspect(db)
