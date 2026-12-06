# Refbound

Refbound M1 stores versioned documentation evidence in a local SQLite database. It ingests committed Markdown from a selected local Git repository and preserves original bytes, source coordinates, and exact package version bindings.

## Local commands

Use Python 3.12 and uv. Initialize an index and select an existing source repository, its stable `namespace/name` identifier, and an explicit ref:

```sh
uv sync --locked --python 3.12
uv run --locked refbound --db evidence.sqlite3 init
uv run --locked refbound --db evidence.sqlite3 ingest \
  --repo /path/to/local/repository --repository example/project \
  --ref refs/tags/v1.2.3 --package example-project --version 1.2.3
uv run --locked refbound --db evidence.sqlite3 list
uv run --locked refbound --db evidence.sqlite3 inspect
```

The commands write JSON to stdout and diagnostics to stderr. Exit codes are `0` for success, `1` for operational failures, and `2` for invalid input or configuration. `init` reports the schema version and effective journal mode. `ingest` returns the exact resolved binding. `list` shows package versions, immutable commits, and source refs. `inspect` opens the database read-only, validates integrity, and reports snapshot and index statistics. The default database path is `refbound.sqlite3` in the current directory.

Use `--config PATH` before the subcommand to load local TOML. A relative `index.path` is resolved beside that file. `--db` overrides it. Limit settings can lower the built-in caps.

```toml
[index]
path = "evidence.sqlite3"

[limits]
files = 500
snapshot_bytes = 4194304
```

## Ingestion

- M1 accepts standard local Git working repositories and bare repositories using SHA-1 or SHA-256. Use `HEAD`, an unambiguous local branch or tag, a fully qualified branch, tag, or remote-tracking ref, or a full commit ID. Annotated tags are peeled to commits. Linked worktrees, symbolic refs other than branch-pointing `HEAD`, reftable, alternates, and partial clones are unsupported.
- Refbound reads committed UTF-8 `.md` and `.markdown` files in deterministic path order. Git operations use a temporary isolated view and read-only object commands. Source symlinks, submodule entries, unsafe paths, and unsupported object types cause ingestion to fail. Working tree changes are ignored. Keep the source object store stable during ingestion.
- Supply the same repository identifier for different local copies of the same upstream repository. Package and version are operator assertions. The store records `local_git_assertion`, the supplied ref, the resolved ref and the full commit ID. A tag name does not authenticate a package release. Equal PEP 440 spellings share one binding, including release components that differ by trailing zeros. Prerelease, postrelease, dev, and local versions have separate exact identities.
- Refbound preserves full file bytes, full heading titles, and occurrence spans. Chunk offsets are half-open byte ranges and display lines are one-based and inclusive. Markdown blocks are grouped within a section. Lists, tables, and fenced code blocks stay intact. An unclosed fence follows the CommonMark parser's span to end of input. An oversized indivisible block, invalid UTF-8, or a NUL byte causes ingestion to fail with file context. Empty files remain in the snapshot with zero occurrences. The derived FTS heading text uses the first 128 characters of each heading title.
- Source, occurrence, and FTS5 writes publish together. Repeating a binding returns the original record. Multiple bindings may point to one snapshot. A conflicting binding is rejected. M1 generates no model embeddings.

### Resource limits

| Limit | Default |
| --- | ---: |
| Source bytes per Markdown file | 512 KiB |
| Source bytes per snapshot | 16 MiB |
| Markdown files per snapshot | 2,000 |
| Chunks per snapshot | 20,000 |
| Chunk grouping target and hard block cap | 4 KiB and 64 KiB |
| Git subprocess deadline and preparation deadline | 10 seconds and 120 seconds |
| SQLite writer busy timeout | 2 seconds |

The caps bound prepared source, text, and metadata on an 8 GB laptop. Preparation keeps only the current file's parser state and uses a temporary Git directory containing at most 64 KiB of source configuration plus the isolated repository metadata. Tree listings and raw tree reads each have an aggregate 8 MiB cap. The importer also caps tree entries at 25,000, object-store entries at 200,000, packed refs at 2 MiB, and child stderr at 8 KiB. Configurable keys match the `Limits` fields in [inputs.py](src/refbound/inputs.py). A failed limit check leaves the existing index intact.

## Development

```sh
uv lock --check
uv sync --locked --offline
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
git diff --check
```

Tests use synthetic repositories and run offline after dependencies are installed. See [M0 verification](docs/m0-verification.md) for model provisioning and [M1 verification](docs/m1-verification.md) for storage checks.

- [Specification and evaluation protocol](SPEC.md)
- [Security requirements](SECURITY.md)
- [Brand guidelines](docs/brand.md)
- [Apache-2.0 license](LICENSE)
