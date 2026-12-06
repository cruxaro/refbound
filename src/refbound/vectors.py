"""Representation identity and transactional vec0 materialization primitives."""

import json
import math
import re
import sqlite3
import struct
from dataclasses import asdict, dataclass, fields
from hashlib import sha256

from refbound.database import require_write
from refbound.inputs import Limits, RefboundError


@dataclass(frozen=True)
class Representation:
    kind: str
    model: str
    model_revision: str
    artifact: str
    artifact_revision: str
    weights_sha256: str
    tokenizer_sha256: str
    config_sha256: str
    preprocessing: str
    query_prefix: str
    document_prefix: str
    pooling: str
    normalized: bool
    dimensions: int
    dtype: str
    metric: str

    def descriptor(self) -> str:
        allowed = {
            "kind": {"synthetic", "model"},
            "dtype": {"float32"},
            "metric": {"l2", "cosine"},
        }
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name in {"normalized", "dimensions"}:
                continue
            if (
                not isinstance(value, str)
                or len(value.encode("utf-8")) > 512
                or (not value and field.name not in {"query_prefix", "document_prefix"})
                or (field.name in allowed and value not in allowed[field.name])
                or (field.name.endswith("_sha256") and not re.fullmatch(r"[0-9a-f]{64}", value))
            ):
                raise RefboundError(f"invalid embedding representation field {field.name}")
        if type(self.normalized) is not bool or (
            type(self.dimensions) is not int or not 1 <= self.dimensions <= 4096
        ):
            raise RefboundError("invalid embedding representation normalization or dimensions")
        encoded = json.dumps(
            asdict(self), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        if len(encoded) > 8192:
            raise RefboundError("embedding representation descriptor exceeds its size limit")
        return encoded

    def fingerprint(self) -> str:
        return _fingerprint(self.descriptor())


def _fingerprint(descriptor: str) -> str:
    return sha256(descriptor.encode("utf-8")).hexdigest()


def _table(representation_id: int) -> str:
    if type(representation_id) is not int or not 0 < representation_id <= 2**63 - 1:
        raise RefboundError("invalid vector representation ID")
    return f"vec_r_{representation_id}"


def _table_sql(rep_id: int, dimensions: int, metric: str) -> str:
    if type(dimensions) is not int or not 1 <= dimensions <= 4096 or metric not in {"l2", "cosine"}:
        raise RefboundError("invalid vec0 dimensions or distance metric")
    return (
        f"CREATE VIRTUAL TABLE {_table(rep_id)} USING vec0("
        f"embedding FLOAT[{dimensions}] distance_metric={metric}, "
        "snapshot_id INTEGER PARTITION KEY)"
    )


def register_representation(db: sqlite3.Connection, representation: Representation) -> int:
    require_write(db)
    descriptor = representation.descriptor()
    fingerprint = _fingerprint(descriptor)
    existing = find_representation(db, representation)
    if existing is not None:
        return existing
    rep_id: int = db.execute(
        """
        INSERT INTO representations(fingerprint, descriptor, kind, dimensions, dtype, metric)
        VALUES (?, ?, ?, ?, ?, ?) RETURNING id
        """,
        (
            fingerprint,
            descriptor,
            representation.kind,
            representation.dimensions,
            representation.dtype,
            representation.metric,
        ),
    ).fetchone()[0]
    db.execute(_table_sql(rep_id, representation.dimensions, representation.metric))
    return rep_id


def find_representation(db: sqlite3.Connection, representation: Representation) -> int | None:
    row = db.execute(
        "SELECT id, fingerprint, descriptor, kind, dimensions, dtype, metric "
        "FROM representations WHERE fingerprint = ?",
        (representation.fingerprint(),),
    ).fetchone()
    if row is None:
        return None
    if _read_representation(row) != representation:
        raise RefboundError("embedding representation fingerprint collision")
    rep_id: int = row[0]
    ddl = db.execute(
        "SELECT sql FROM sqlite_schema WHERE type = 'table' AND name = ?", (_table(rep_id),)
    ).fetchone()
    if ddl != (_table_sql(rep_id, representation.dimensions, representation.metric),):
        raise RefboundError("missing or incompatible vec0 representation index")
    return rep_id


def _read_representation(row: tuple[int, str, str, str, int, str, str]) -> Representation:
    _, fingerprint, descriptor, kind, dimensions, dtype, metric = row
    try:
        representation = Representation(**json.loads(descriptor))
        if (
            representation.descriptor() != descriptor
            or _fingerprint(descriptor) != fingerprint
            or (
                representation.kind,
                representation.dimensions,
                representation.dtype,
                representation.metric,
            )
            != (kind, dimensions, dtype, metric)
        ):
            raise RefboundError("embedding representation descriptor or fingerprint mismatch")
    except (ValueError, TypeError) as error:
        raise RefboundError("invalid stored embedding representation descriptor") from error
    return representation


def _representation(db: sqlite3.Connection, rep_id: int) -> Representation:
    row = db.execute(
        "SELECT id, fingerprint, descriptor, kind, dimensions, dtype, metric "
        "FROM representations WHERE id = ?",
        (rep_id,),
    ).fetchone()
    if row is None:
        raise RefboundError("unknown embedding representation")
    return _read_representation(row)


def validate_embedding(rep: Representation, vector: bytes) -> None:
    if not isinstance(vector, bytes) or len(vector) != 4 * rep.dimensions:
        raise RefboundError("embedding byte length does not match float32 representation")
    values = struct.unpack(f"={rep.dimensions}f", vector)
    if not all(math.isfinite(value) for value in values):
        raise RefboundError("embedding contains non-finite values")
    norm = math.hypot(*values)
    if (rep.normalized and not math.isclose(norm, 1, rel_tol=1e-4)) or (
        rep.metric == "cosine" and norm == 0
    ):
        raise RefboundError("embedding normalization does not match its representation")


def put_embedding(
    db: sqlite3.Connection, representation_id: int, chunk: str, vector: bytes
) -> None:
    require_write(db)
    validate_embedding(_representation(db, representation_id), vector)
    existing = db.execute(
        "SELECT vector FROM embeddings WHERE representation_id = ? AND chunk_sha256 = ?",
        (representation_id, chunk),
    ).fetchone()
    if existing is None:
        db.execute("INSERT INTO embeddings VALUES (?, ?, ?)", (representation_id, chunk, vector))
    elif existing[0] != vector:
        raise RefboundError("embedding bytes conflict for this chunk and representation")


def validate_partition(
    db: sqlite3.Connection,
    rep_id: int,
    snapshot_id: int,
    representation: Representation | None = None,
) -> int:
    table = _table(rep_id)
    expected = db.execute(
        "SELECT count(DISTINCT chunk_sha256) FROM occurrences WHERE snapshot_id = ?", (snapshot_id,)
    ).fetchone()[0]
    if expected > Limits().chunks:
        raise RefboundError("vector partition exceeds the snapshot chunk limit")
    actual = db.execute(
        """
        SELECT count(*) FROM vector_entries v
        WHERE v.representation_id = ? AND v.snapshot_id = ? AND EXISTS (
            SELECT 1 FROM occurrences o
            WHERE o.snapshot_id = v.snapshot_id AND o.chunk_sha256 = v.chunk_sha256
        )
        """,
        (rep_id, snapshot_id),
    ).fetchone()[0]
    indexed = db.execute(
        f"SELECT count(*) FROM {table} WHERE snapshot_id = ?", (snapshot_id,)
    ).fetchone()[0]
    if expected != actual or indexed != actual:
        raise RefboundError("vector partition does not cover exactly its snapshot chunks")
    for row_id, vector in db.execute(
        """
        SELECT v.id, e.vector FROM vector_entries v
        JOIN embeddings e USING(representation_id, chunk_sha256)
        WHERE v.representation_id = ? AND v.snapshot_id = ?
        """,
        (rep_id, snapshot_id),
    ):
        row = db.execute(
            f"SELECT snapshot_id, embedding FROM {table} WHERE rowid = ?", (row_id,)
        ).fetchone()
        if row != (snapshot_id, vector):
            raise RefboundError("vec0 row disagrees with its snapshot or embedding")
        if representation is not None:
            validate_embedding(representation, vector)
    return int(expected)


def activate_partition(db: sqlite3.Connection, rep_id: int, snapshot_id: int) -> None:
    """Publish a complete snapshot partition using already computed embedding bytes."""
    require_write(db)
    rep = _representation(db, rep_id)
    table = _table(rep_id)
    if db.execute(
        "SELECT 1 FROM vector_coverage WHERE representation_id = ? AND snapshot_id = ?",
        (rep_id, snapshot_id),
    ).fetchone():
        validate_partition(db, rep_id, snapshot_id)
        return
    for chunk, vector in db.execute(
        """
        SELECT scope.chunk_sha256, e.vector
        FROM (SELECT DISTINCT chunk_sha256 FROM occurrences WHERE snapshot_id = ?) scope
        LEFT JOIN embeddings e ON e.chunk_sha256 = scope.chunk_sha256 AND e.representation_id = ?
        ORDER BY scope.chunk_sha256
        """,
        (snapshot_id, rep_id),
    ):
        if vector is None:
            raise RefboundError("cannot activate a vector partition with missing embeddings")
        validate_embedding(rep, vector)
        row_id = db.execute(
            "INSERT INTO vector_entries(representation_id, snapshot_id, chunk_sha256) "
            "VALUES (?, ?, ?) RETURNING id",
            (rep_id, snapshot_id, chunk),
        ).fetchone()[0]
        db.execute(
            f"INSERT INTO {table}(rowid, snapshot_id, embedding) VALUES (?, ?, ?)",
            (row_id, snapshot_id, vector),
        )
    validate_partition(db, rep_id, snapshot_id)
    db.execute("INSERT INTO vector_coverage VALUES (?, ?)", (rep_id, snapshot_id))


def validate_vectors(db: sqlite3.Connection) -> None:
    tables = {
        name: sql
        for name, sql in db.execute(
            "SELECT name, sql FROM sqlite_schema WHERE type = 'table' "
            "AND name GLOB 'vec_r_[0-9]*' AND name NOT GLOB 'vec_r_*_*'"
        )
    }
    for row in db.execute(
        "SELECT id, fingerprint, descriptor, kind, dimensions, dtype, metric FROM representations"
    ):
        rep_id = row[0]
        rep = _read_representation(row)
        table = _table(rep_id)
        if tables.pop(table, None) != _table_sql(rep_id, rep.dimensions, rep.metric):
            raise RefboundError("missing or incompatible vec0 representation index")
        for (vector,) in db.execute(
            "SELECT vector FROM embeddings WHERE representation_id = ?", (rep_id,)
        ):
            validate_embedding(rep, vector)
        for (snapshot_id,) in db.execute(
            "SELECT snapshot_id FROM vector_coverage WHERE representation_id = ?", (rep_id,)
        ):
            validate_partition(db, rep_id, snapshot_id)
        rows = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        covered = db.execute(
            """
            SELECT count(*) FROM vector_entries v JOIN vector_coverage a
            USING(representation_id, snapshot_id) WHERE v.representation_id = ?
            """,
            (rep_id,),
        ).fetchone()[0]
        mappings = db.execute(
            "SELECT count(*) FROM vector_entries WHERE representation_id = ?", (rep_id,)
        ).fetchone()[0]
        if rows != covered or mappings != covered:
            raise RefboundError("vec0 index contains unmapped or unpublished rows")
    if tables:
        raise RefboundError("database contains a vec0 index with no representation")


def partition_knn_sql(representation_id: int) -> str:
    # sqlite-vec consumes both MATCH and the partition equality inside xBestIndex.
    return (
        f"SELECT rowid, distance FROM {_table(representation_id)} "
        "WHERE embedding MATCH ? AND k = ? AND snapshot_id = ? ORDER BY distance"
    )
