# M1 verification

Verified on December 5, 2026, using the Apple M2 MacBook Air with 8 GB RAM, uv 0.13.13, CPython 3.12.16, SQLite 3.54.1, and the existing dependency lock. The clean local `main` and private GitHub remote HEAD matched the approved baseline `6f6c1f8013aec85d838a58be9abdd34c9bc945b9`.

## Environment and checks

`UV_NO_CACHE=1 uv pip list --python .venv/bin/python` listed the installed distributions, and the four baseline tests passed before implementation. VS Code's `No module named pip` message reflects an editor command that expects a pip module. uv manages the environment directly. The existing interpreter and global settings were kept. A targeted reinstall of the editable Refbound package restored its source import after a local editable-install failure during verification. Dependencies and `uv.lock` are unchanged.

Run the [development checks](../README.md#development) from the repository root. In the restricted workspace, `UV_NO_CACHE=1` allowed these commands to run without writing to the global uv cache. The local gate passed all 48 tests including the four M0 probes, Ruff lint and format, strict mypy, the offline lock and sync checks, and `git diff --check`. An offline wheel build included the `refbound` script registration and migration SQL.

Context7 tools were unavailable in the session. The Context7 library-resolution endpoint returned HTTP 429 with a monthly quota error. The integration checks used installed markdown-it-py 4.3.0 token and normalization code, packaging 26.4's `Version` and canonicalization functions, the sqlite-vec 0.1.9 wheel and M0 partition probe, and primary references. [Python 3.12 SQLite API](https://docs.python.org/3.12/library/sqlite3.html), [FTS5](https://sqlite.org/fts5.html), [sqlite-vec partition keys](https://alexgarcia.xyz/sqlite-vec/features/vec0.html#partition-keys), [Git revision parsing](https://git-scm.com/docs/git-rev-parse)

## Storage and acceptance evidence

Migration `001.sql` sets SQLite `application_id` to `0x52454642` and `user_version` to `1`.

| Schema | Contract |
| --- | --- |
| `repositories`, `snapshots`, `version_bindings` | Repository and full commit identify a snapshot. Canonical package and PEP 440 identity identify a binding. Each binding retains the submitted ref, the resolved ref, and its provenance. |
| `source_files`, `headings` | A snapshot owns paths, original file bytes, Git blob IDs, SHA-256 digests, and file-local heading hierarchies. |
| `chunks`, `occurrences` | SHA-256 and byte equality govern chunk reuse. An occurrence retains its own snapshot, file, heading, byte span, display lines, and derived text. |
| `occurrence_fts` | One FTS5 row per occurrence ID. Publication and inspection compare the virtual row with its ordinary row. |
| `representations`, `embeddings` | Canonical JSON fingerprints include representation kind, model and artifact revisions, weight, tokenizer and config digests, preprocessing, prefixes, pooling, normalization, dimensions, dtype, and distance metric. Reusable embedding bytes are keyed by representation and chunk. |
| `vector_entries`, `vector_coverage`, generated `vec_r_<id>` tables | Each indexed row belongs to one representation, snapshot and chunk. vec0 partitions by snapshot. An ordinary foreign-keyed mapping binds the row to its embedding. A coverage row marks a verified complete partition. |

The integration fixtures verified unchanged text, changed text, removed documents, renamed paths, repeated heading names, separate source attribution across repositories, repeated ingestion, and distinct version bindings sharing a commit. The lexical adversarial fixture returned both requested and out-of-scope matches without scope and only the requested snapshot's matching rows with scope. Wrong-version lure text had no row in the requested snapshot. UTF-8 and CRLF quotes reconstructed exactly from original bytes and stored offsets.

An injected failure after migration DDL rolled back the schema, application ID and version. Reinitialization and reopening succeeded. An interrupt after snapshot and FTS writes rolled back all affected rows. Foreign keys rejected cross-snapshot and cross-file references. A WAL reader opened mid-ingestion saw only the old snapshot and retained that view across commit. A fresh reader saw the complete new snapshot and its FTS row. FTS5 inspection rejected missing, orphaned, misattributed and altered virtual rows. The synthetic vector tests verified reusable embeddings, partition mapping, strict partition selection, rollback of vec0 creation and insertion, and rejection of orphan vectors.

Git tests exercised ref ambiguity, option injection, invalid revision syntax, SHA-256 object IDs, annotated and packed tags, unsafe paths and symlinks, submodule entries, alternates, inherited Git settings, a tampered tree digest, and subprocess output and time limits. The importer verified the tag chain, commit, trees, and selected blobs before publication. Source files from the worktree were ignored. Bounds and invalid Markdown inputs failed before publication.

## Synthetic smoke measurement

One fresh database on the host above. Timings include Git reads, parsing, connection setup and the publication transaction. Peak RSS is the Python process high-water mark on macOS, including imports and fixture orchestration. Git child RSS is outside that number.

| Version | Commit | Files | Source bytes | Occurrences | Distinct chunks within snapshot | Ingestion |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1.0 | `f9715a574e31195e2e4daf4146944e652e238a92` | 4 | 117 | 6 | 5 | 111.01 ms |
| 2.0 | `d166c01023014105fec6dd4e4787e7f380409a0e` | 3 | 149 | 5 | 4 | 91.57 ms |

The two snapshots produced 11 occurrences and six globally stored chunks, reusing chunk bytes for five occurrences. The closed SQLite file was 143,360 bytes. Peak Python RSS was 39,780,352 bytes. The run used no models. This is a synthetic smoke measurement.

```sh
uv run --locked --offline python - <<'PY'
import resource
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, "tests")
from test_m1_store import history, index
from refbound.database import connection, initialize
from refbound.store import inspect

with TemporaryDirectory() as directory:
    root = Path(directory)
    repo, first, second = history.__wrapped__(root)
    path = root / "evidence.sqlite3"
    initialize(path)
    times = []
    for ref, version in [("v1", "1.0"), ("v2", "2.0")]:
        start = monotonic()
        index(path, repo, ref, version)
        times.append(round(1000 * (monotonic() - start), 2))
    with connection(path) as db:
        print(first, second)
        print(inspect(db))
    print("ingest_ms", times, "db_bytes", path.stat().st_size)
    print("peak_process_rss", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
PY
```

## Real corpus preparation

Rechecked the six license files at the exact [M0-selected commits](m0-verification.md#evaluation-corpus-candidates). Pydantic 1.10.15 and 2.7.4 were MIT, HTTPX 0.27.2 and 0.28.1 were BSD-3-Clause, and FastAPI 0.99.1 and 0.100.0 were MIT. Per-file and linked-asset notices still require review before any actual corpus import. No third-party documentation was imported, and no real-corpus ingestion measurements were collected.

## M2 vector activation contract

M2 can compute model embeddings outside the write transaction using the full artifact and preprocessing fingerprint. A representation uses its own vec0 table with the declared dimensions and metric. Cache validated embedding bytes by representation and chunk. For each snapshot, validate the exact distinct chunk set, map each vec0 row to its ordinary embedding and snapshot membership, and commit the partition coverage row with its index rows in the same transaction. Retrieval must require coverage for the exact snapshot and a model representation before any scoped vec0 query. A rollout that needs readiness across multiple snapshots can build complete partitions first and switch its selected representation only after all required coverage rows exist. Newly ingested snapshots require their own coverage. M1 includes deterministic synthetic embedding tests and creates no model representations during ingestion.

## Release check

Check the workflow triggered by the pushed commit and verify its head SHA and successful conclusion:

```sh
gh run list --repo orivstelq/refbound --commit "$(git rev-parse HEAD)" --event push
```
