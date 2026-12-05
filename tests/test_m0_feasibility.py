"""Offline probes for SQLite, static parsing and MCP stdio."""

import asyncio
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
import sqlite_vec
from griffe import Function, GriffeLoader
from markdown_it import MarkdownIt
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from packaging.specifiers import SpecifierSet
from packaging.version import Version


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path, autocommit=True)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.enable_load_extension(True)
        try:
            sqlite_vec.load(connection)  # The locked wheel supplies the extension path.
        finally:
            connection.enable_load_extension(False)
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def test_sqlite_scoping_rollback_and_persistence(tmp_path: Path) -> None:
    path = tmp_path / "fixture.sqlite"
    partition_knn = """
        SELECT rowid, distance FROM vectors
        WHERE embedding MATCH ? AND k = ? AND snapshot_id = ?
        ORDER BY distance
    """
    with closing(connect(path)) as db:
        assert db.execute("SELECT vec_version()").fetchone()[0].startswith("v")
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        db.executescript("""
            CREATE TABLE snapshot(id INTEGER PRIMARY KEY, version TEXT NOT NULL UNIQUE);
            CREATE TABLE occurrence(
                id INTEGER PRIMARY KEY,
                snapshot_id INTEGER NOT NULL REFERENCES snapshot(id),
                body TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE words USING fts5(body);
            CREATE VIRTUAL TABLE vectors USING vec0(
                embedding FLOAT[2], snapshot_id INTEGER PARTITION KEY
            );
        """)
        db.execute("BEGIN")
        db.executemany("INSERT INTO snapshot VALUES (?, ?)", [(1, "1.0"), (2, "2.0")])
        for row_id, snapshot_id, text, vector in (
            (1, 1, "legacy configure", "[0,1]"),
            (2, 2, "current initialize", "[1,0]"),
            (3, 1, "legacy defaults", "[-1,0]"),
        ):
            db.execute("INSERT INTO occurrence VALUES (?, ?, ?)", (row_id, snapshot_id, text))
            db.execute("INSERT INTO words(rowid, body) VALUES (?, ?)", (row_id, text))
            db.execute(
                "INSERT INTO vectors(rowid, embedding, snapshot_id) VALUES (?, ?, ?)",
                (row_id, vector, snapshot_id),
            )
        db.execute("COMMIT")

        # The global closest row belongs to 2.0. The partition must act before k=1.
        assert db.execute(
            """
            SELECT rowid FROM vectors
            WHERE embedding MATCH ? AND k = ? ORDER BY distance
            """,
            ("[1,0]", 1),
        ).fetchall() == [(2,)]
        assert db.execute(partition_knn, ("[1,0]", 1, 1)).fetchall() == [(1, pytest.approx(2**0.5))]
        assert db.execute(partition_knn, ("[1,0]", 1, 2)).fetchall() == [(2, 0.0)]
        assert db.execute(partition_knn, ("[1,0]", 1, 99)).fetchall() == []

        db.execute("BEGIN")
        db.execute("INSERT INTO snapshot VALUES (?, ?)", (3, "3.0"))
        db.execute("INSERT INTO occurrence VALUES (?, ?, ?)", (4, 3, "transient evidence"))
        db.execute("INSERT INTO words(rowid, body) VALUES (?, ?)", (4, "transient evidence"))
        db.execute(
            "INSERT INTO vectors(rowid, embedding, snapshot_id) VALUES (?, ?, ?)",
            (4, "[1,0]", 3),
        )
        assert db.execute(partition_knn, ("[1,0]", 1, 3)).fetchall() == [(4, 0.0)]
        assert db.execute(
            "SELECT rowid FROM words WHERE words MATCH ?", ('"transient"',)
        ).fetchall() == [(4,)]
        # Force a real failure after all three kinds of write, then abort the transaction.
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            db.execute("INSERT INTO occurrence VALUES (?, ?, ?)", (5, 999, "invalid"))
        db.execute("ROLLBACK")
        assert db.execute("SELECT id FROM snapshot WHERE id = 3").fetchall() == []
        assert db.execute("SELECT id FROM occurrence WHERE id = 4").fetchall() == []
        assert (
            db.execute("SELECT rowid FROM words WHERE words MATCH ?", ('"transient"',)).fetchall()
            == []
        )
        assert db.execute(partition_knn, ("[1,0]", 1, 3)).fetchall() == []

    with closing(connect(path)) as db:
        assert db.execute("SELECT version FROM snapshot ORDER BY id").fetchall() == [
            ("1.0",),
            ("2.0",),
        ]
        assert db.execute("SELECT id FROM occurrence ORDER BY id").fetchall() == [(1,), (2,), (3,)]
        assert db.execute(
            "SELECT rowid FROM words WHERE words MATCH ? ORDER BY rowid", ('"legacy"',)
        ).fetchall() == [(1,), (3,)]
        assert (
            db.execute("SELECT rowid FROM words WHERE words MATCH ?", ('"transient"',)).fetchall()
            == []
        )
        assert db.execute(partition_knn, ("[1,0]", 1, 1)).fetchall() == [(1, pytest.approx(2**0.5))]
        assert db.execute(partition_knn, ("[1,0]", 1, 3)).fetchall() == []


def test_griffe_static_analysis(tmp_path: Path) -> None:
    package = tmp_path / "refbound_probe_fixture"
    package.mkdir()
    source = package / "__init__.py"
    source.write_text(
        'raise RuntimeError("fixture executed")\n'
        "\ndef configure(timeout: float = 1.0) -> bool:\n"
        '    """Configure the fixture."""\n'
        "    return True\n",
        encoding="utf-8",
    )
    module = GriffeLoader(
        search_paths=[tmp_path], allow_inspection=False, force_inspection=False
    ).load(source, submodules=False)
    function = module["configure"]
    assert isinstance(function, Function)
    assert function.docstring is not None
    assert function.docstring.value == "Configure the fixture."
    assert function.parameters["timeout"].default == "1.0"
    assert str(function.returns) == "bool"
    assert "refbound_probe_fixture" not in sys.modules


def test_markdown_and_pep440() -> None:
    tokens = MarkdownIt().parse("# Fixture\n\nConfigure the fixture.\n")
    assert [(token.type, token.map) for token in tokens if token.nesting == 1] == [
        ("heading_open", [0, 1]),
        ("paragraph_open", [2, 3]),
    ]
    assert Version("v2.0RC1") == Version("2.0rc1")
    assert not SpecifierSet(">=1,<3").contains("2.0rc1", prereleases=False)
    assert SpecifierSet("==2.0rc1").contains("2.0rc1")


async def stdio_fixture() -> None:
    server = Server("refbound-m0-probe", version="0")
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options(), raise_exceptions=True)


def test_mcp_stdio_round_trip(tmp_path: Path) -> None:
    async def round_trip() -> None:
        params = StdioServerParameters(
            command=sys.executable, args=[str(Path(__file__).resolve())], cwd=tmp_path
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=10) as client:
                result = await client.initialize()
                assert result.server_info.name == "refbound-m0-probe"
                await client.send_ping()

    asyncio.run(round_trip())


if __name__ == "__main__":
    asyncio.run(stdio_fixture())
