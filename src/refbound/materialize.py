"""Resume bounded embedding work and atomically activate a complete partition."""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from refbound.database import connection, transaction
from refbound.embeddings import REPRESENTATION, Embedded
from refbound.inputs import InputError, Limits, RefboundError
from refbound.store import Binding, lookup_version
from refbound.vectors import (
    Representation,
    activate_partition,
    find_representation,
    put_embedding,
    register_representation,
    validate_embedding,
)


@dataclass(frozen=True)
class Materialization:
    scope: Binding
    representation_fingerprint: str
    chunks: int
    generated: int
    reused: int
    truncated_generated: int
    coverage: str = "complete"


def _batch(
    db: sqlite3.Connection, snapshot: int, rep: int, after: str, batch_size: int
) -> list[tuple[str, bytes, bytes | None]]:
    return db.execute(
        """
        SELECT scope.chunk_sha256, c.original, e.vector
        FROM (
            SELECT DISTINCT chunk_sha256 FROM occurrences
            WHERE snapshot_id = ? AND chunk_sha256 > ?
            ORDER BY chunk_sha256 LIMIT ?
        ) scope LEFT JOIN chunks c ON c.sha256 = scope.chunk_sha256
        LEFT JOIN embeddings e ON e.representation_id = ? AND e.chunk_sha256 = scope.chunk_sha256
        ORDER BY scope.chunk_sha256
        """,
        (snapshot, after, batch_size, rep),
    ).fetchall()


def materialize(
    path: Path,
    package: str,
    version: str,
    batch_size: int,
    embed: Callable[[Sequence[bytes]], list[Embedded]],
    representation: Representation = REPRESENTATION,
) -> Materialization:
    if type(batch_size) is not int or not 1 <= batch_size <= 16:
        raise InputError("embedding batch size must be an integer from 1 to 16")
    with connection(path, "rw") as db:
        scope = lookup_version(db, package, version)
        if scope is None:
            raise RefboundError("exact snapshot is unavailable; ingest it before building vectors")
        snapshot_id = scope.snapshot_id
        with transaction(db, write=True):
            rep_id = register_representation(db, representation)
        after = ""
        total = generated = truncated = 0
        while rows := _batch(db, snapshot_id, rep_id, after, batch_size):
            total += len(rows)
            if total > Limits().chunks:
                raise RefboundError("snapshot exceeds the embedding chunk limit")
            missing = []
            for digest, raw, existing in rows:
                if (
                    not isinstance(raw, bytes)
                    or len(raw) > Limits().chunk_bytes
                    or (sha256(raw).hexdigest() != digest)
                ):
                    raise RefboundError("cannot embed a missing or corrupt source chunk")
                if existing is None:
                    missing.append((digest, raw))
                else:
                    validate_embedding(representation, existing)
            if missing:
                vectors = embed([raw for _, raw in missing])
                if len(vectors) != len(missing):
                    raise RefboundError("embedding batch returned an unexpected count")
                for result in vectors:
                    validate_embedding(representation, result.vector)
                with transaction(db, write=True):
                    for (digest, _), result in zip(missing, vectors, strict=True):
                        # A concurrent build may have filled the cache during inference.
                        cached = db.execute(
                            "SELECT vector FROM embeddings "
                            "WHERE representation_id = ? AND chunk_sha256 = ?",
                            (rep_id, digest),
                        ).fetchone()
                        if cached is not None:
                            validate_embedding(representation, cached[0])
                        else:
                            put_embedding(db, rep_id, digest, result.vector)
                generated += len(vectors)
                truncated += sum(result.truncated for result in vectors)
            after = rows[-1][0]

        with transaction(db, write=True):
            if find_representation(db, representation) != rep_id:
                raise RefboundError("embedding representation changed before activation")
            activate_partition(db, rep_id, snapshot_id)
        return Materialization(
            scope, representation.fingerprint(), total, generated, total - generated, truncated
        )
