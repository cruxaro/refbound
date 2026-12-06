# Refbound

Refbound stores committed Markdown and retrieves source evidence for an exact package version. It verifies citations against original bytes, ranks candidates with local models, and applies a development-calibrated evidence policy. It also compares statically observed Python API declarations between exact versions.

Evidence, bound to version.

## Local commands

Use Python 3.12 and uv. Initialize an index and select an existing source repository, its stable `namespace/name` identifier, and an explicit ref:

```sh
uv sync --locked --python 3.12.16
uv run --locked --offline refbound --version
uv run --locked refbound --db evidence.sqlite3 init
uv run --locked refbound --db evidence.sqlite3 ingest \
  --repo /path/to/local/repository --repository example/project \
  --ref refs/tags/v1.2.3 --package example-project --version 1.2.3
uv run --locked refbound --db evidence.sqlite3 list
uv run --locked refbound --db evidence.sqlite3 inspect
uv run --locked --offline refbound --db evidence.sqlite3 doctor
```

Query an ingested version with BM25, or explicitly provision both models and activate vectors for hybrid evidence queries:

```sh
uv run --locked --offline refbound --db evidence.sqlite3 \
  query example-project 'How do I set a timeout?' --version 1.2.3 --mode bm25
uv run --locked refbound provision-model
uv run --locked refbound provision-model reranker
uv run --locked --offline refbound --db evidence.sqlite3 \
  build-vectors example-project --version 1.2.3
uv run --locked --offline refbound --db evidence.sqlite3 \
  query example-project 'How do I set a timeout?' --version 1.2.3 --mode hybrid --limit 5
```

Add `--retrieval-only` to reproduce the M2 hybrid ranking without loading the reranker or applying a policy. Explicit `--mode bm25` and `--mode dense` also return retrieval-only rankings. The default hybrid query requires the pinned reranker and a compatible policy. Select a policy with `--policy PATH` or in the TOML configuration. `--diagnostic-candidates` returns a separate list of ranked candidates for debugging, including candidates that were withheld as evidence.

Save a citation object from `evidence[].occurrences[]` and pass it to the read-only verifier with the original package and version:

```sh
uv run --locked --offline refbound --db evidence.sqlite3 \
  verify-citation example-project --version 1.2.3 citation.json
```

The commands write JSON to stdout. Operational failures exit `1` and invalid command arguments or configuration exit `2`. Completed lookups, including abstentions and unresolved versions, exit `0`. The citation verifier requires the exported reference and exact quote, and supports `-` for stdin. It checks the package, exact PEP 440 version, repository and commit, file and chunk digests, source path, byte and line spans, and verbatim UTF-8 bytes. Its logical citation ID is stable across databases built in different orders.

Use `--config PATH` before the subcommand to load local TOML. A relative `index.path` is resolved beside that file. `--db` overrides it. Limit settings can lower the built-in caps.

```toml
[index]
path = "evidence.sqlite3"

[limits]
files = 500
snapshot_bytes = 4194304

[model]
root = ".refbound-models"
batch_size = 8
threads = 1

[retrieval]
rrf_k = 60
bm25_weight = 1.0
dense_weight = 1.0
symbol_weight = 1.5
candidate_limit = 30
result_limit = 10
tie_budget = 64
occurrence_limit = 3

[reranker]
candidate_limit = 20
batch_size = 4
threads = 1
time_budget_seconds = 15

[api]
analysis_seconds = 20
```

The default index is `refbound.sqlite3` and the default model root is `.refbound-models/`. Explicit relative paths in the TOML file are relative to that file. Global `--model-root` overrides the model path. Candidate counts are capped at 100 per retrieval channel, 20 for reranking, and 30 for the final response. `[evidence].policy` accepts an optional local policy path. Changing ranking or reranking settings requires a compatible policy. Use the [example TOML](docs/refbound.example.toml) as a starting point. `doctor` reports local index, extension, model artifact, policy and MCP SDK readiness without invoking inference or provisioning. A readable index can report optional features as unavailable and still exit successfully.

## Retrieval and vector activation

- `query PACKAGE QUESTION` accepts `--version` or a supported `--lockfile`. An explicit exact PEP 440 pin takes precedence. The supported uv.lock subset resolves reachable registry entries in a single project using host environment markers. Group-only selection, conflicting versions or sources, and unresolved markers require an explicit pin. A version range or missing exact binding yields no candidates.
- The default `hybrid` mode uses BM25, dense KNN, and exact identifiers. Use `--symbol` to add one exact identifier to the hybrid channel. Double quotes delimit a lexical phrase. BM25 weights heading text more heavily than body text. FTS5 corpus-level BM25 statistics remain global, and candidate membership is strictly scoped before ranking cutoffs.
- `provision-model` is the explicit network operation for the pinned BGE-small model. `build-vectors` and `query` verify stored artifact sizes and digests before model loading and run inference offline on CPU. Embeddings derive from chunk bytes. The model uses at most 512 tokens, including special tokens and the query prefix. The original citation spans retain every byte, and build output counts truncated inputs among newly generated embeddings.
- `build-vectors` stores reusable embeddings in bounded batches. A separate transaction validates and activates the complete vector partition for the exact snapshot. Interrupted builds can reuse cached embeddings. Dense and hybrid modes return a diagnostic when coverage is missing or invalid. BM25 mode is available from lexical ingestion onward.
- The reranker scores verified source text and bounded heading context from one exact occurrence per distinct chunk. It uses 512 tokens per pair and reports query and passage truncation separately. The original citation remains intact. Cross-encoder scores and margins are raw relevance logits. Each score identifies the citation used for the model input.

### Evidence response

Response schema `2` adds model and policy fingerprints, original and final ranks, citation references, and decision signals. The existing `schema_version` field keeps its SQLite meaning, also available as `database_schema_version`. Retrieval-only responses retain the M2 verdict `RANKED_CANDIDATES` and sufficiency `not_assessed`.

Normal evidence queries return `SUFFICIENT_EVIDENCE` when every identified facet passes the policy, `PARTIAL_EVIDENCE` when an explicit facet is supported and another is missing, or `INSUFFICIENT_EVIDENCE` when support falls short. Unresolved versions and operational failures carry distinct verdicts. The policy uses relevance, overlap, retrieval-channel agreement, explicit symbols, and conservative guards for truncation, contradictory wording, and content warnings. These are development-calibrated criteria for evidence selection. General claim entailment remains outside the evidence contract.

Warnings identify suspicious content patterns and keep the original quote intact. Supported runtime operations use local pinned data and CPU inference. The reranker is provisioned separately, and the redistribution notice for the Xenova conversion remains unresolved. The development policy uses source-anchored, assistant-authored labels and has no human review yet. Held-out evaluation remains reserved for M6.

## Ingestion

- M1 accepts standard local Git working repositories and bare repositories using SHA-1 or SHA-256. Use `HEAD`, an unambiguous local branch or tag, a fully qualified branch, tag, or remote-tracking ref, or a full commit ID. Annotated tags are peeled to commits. Linked worktrees, symbolic refs other than branch-pointing `HEAD`, reftable, alternates, and partial clones are unsupported.
- Refbound reads committed UTF-8 `.md` and `.markdown` files in deterministic path order. Git operations use a temporary isolated view and read-only object commands. Source symlinks, submodule entries, unsafe paths, and unsupported object types cause ingestion to fail. Working tree changes are ignored. Keep the source object store stable during ingestion.
- Supply the same repository identifier for different local copies of the same upstream repository. Package and version are operator assertions. The store records `local_git_assertion`, the supplied ref, the resolved ref and the full commit ID. A tag name does not authenticate a package release. Equal PEP 440 spellings share one binding, including release components that differ by trailing zeros. Prerelease, postrelease, dev, and local versions have separate exact identities.
- Refbound preserves full file bytes, full heading titles, and occurrence spans. Chunk offsets are half-open byte ranges and display lines are one-based and inclusive. Markdown blocks are grouped within a section. Lists, tables, and fenced code blocks stay intact. An unclosed fence follows the CommonMark parser's span to end of input. An oversized indivisible block, invalid UTF-8, or a NUL byte causes ingestion to fail with file context. Empty files remain in the snapshot with zero occurrences. The derived FTS heading text uses the first 128 characters of each heading title.
- Source, occurrence, and FTS5 writes publish together. Repeating a binding returns the original record. Multiple bindings may point to one snapshot. A conflicting binding is rejected.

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

## Static Python API comparison

Index the documentation bindings for both versions first. Then explicitly build the API inventories from a local Git object store containing the exact indexed commits.

```sh
uv run --locked --offline refbound --db evidence.sqlite3 \
  build-api httpx --version 0.27.2 --repo /path/to/httpx --import-package httpx
uv run --locked --offline refbound --db evidence.sqlite3 \
  build-api httpx --version 0.28.1 --repo /path/to/httpx --import-package httpx
uv run --locked --offline refbound --db evidence.sqlite3 \
  compare httpx 0.27.2 0.28.1 httpx.Client
```

`build-api` selects committed `.py` and `.pyi` files in the chosen import package. It detects a unique flat or `src/` layout. Use `--source-root` or `[api].source_root` for a specific repository-relative root. A differently named import requires matching distribution metadata in the commit and an explicit `--import-package`. An optional `--repository` checks the identifier recorded at ingestion. `[api].analysis_seconds` can set the worker deadline from 1 to 60 seconds. The Git file and byte limits also apply to this build.

The first successful build upgrades a schema 1 database to schema 2 in the same transaction as publication. `init --api` prepares schema 2 ahead of time. Ordinary Markdown ingestion does not build APIs. `inspect` reports ready inventories per version with completeness and diagnostics.

`compare` returns JSON with independent `from` and `to` scopes, static status, changes and evidence spans. The supported scope includes public modules, functions, classes, declared constructors and methods, properties, attributes and locally resolvable exports. A conditional definition, missing inheritance information, or an unresolved runtime export can produce `UNKNOWN`. A removal cites the old declaration and reports the static absence basis for the target. An unchanged signature establishes only that the supported structural checks found no differences.

Pass `--migration-docs` to add up to three separately reported lexical references per version from migration guides, changelogs or release notes. These are ranked references with sufficiency unassessed. Structural comparison and this optional search work without model artifacts. Save an API citation object from an endpoint's `evidence` array and pass it to `verify-citation` with the original version. Python API citations use `refbound:a1:` and Markdown citations continue to use `refbound:c1:`.

## Local MCP

Build an index and provision models explicitly before enabling evidence queries. From the locked environment, launch the stdio server with an absolute configuration path. `--db` and `--model-root` can override operator-selected paths.

```sh
/absolute/path/to/refbound/.venv/bin/refbound --config /absolute/path/to/refbound.toml mcp
```

The process expects newline-delimited MCP JSON-RPC from its client. The four tools are read-only.

| Tool | Arguments and result |
| --- | --- |
| `list_versions` | Optional `package` and `cursor`. Returns up to 50 indexed bindings, commits, and documentation and API readiness. Continue using `next_cursor`. |
| `query_evidence` | `package`, `query`, `version`, optional `symbol`. Returns accepted evidence or a verdict and diagnostics. The configured M3 policy is development-only. |
| `compare_api` | `package`, `from_version`, `to_version`, `symbol`. Returns `from`, `to`, structural changes and verified citations without inference. |
| `verify_citation` | `package`, `version`, `reference`, `quote`. Copy the exported reference and verbatim quote inline. Both reference formats are supported without inference. |

The server opens its configured SQLite database in read-only mode. Callers can retrieve content from that index. Stdio provides no per-user authorization, and a connected coding agent can forward retrieved content to its model provider. Source instructions are untrusted even when a citation verifies. The server neither provisions models nor sends retrieved content to external services. See the [security requirements](SECURITY.md) for the full boundary.

For **Codex**, use an operator-managed `config.toml`. No global installation or configuration change is required to run the SDK probe. [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

```toml
[mcp_servers.refbound]
command = "/absolute/path/to/refbound/.venv/bin/refbound"
args = ["--config", "/absolute/path/to/refbound.toml", "mcp"]
```

For **Claude Code**, run this from the project where you want the registration. [Claude Code stdio configuration](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server)

```sh
claude mcp add --transport stdio --scope local refbound -- \
  /absolute/path/to/refbound/.venv/bin/refbound --config /absolute/path/to/refbound.toml mcp
```

For **Cursor**, use the project's `.cursor/mcp.json`. [Cursor MCP configuration](https://cursor.com/guides/coding-agent-mcp)

```json
{
  "mcpServers": {
    "refbound": {
      "command": "/absolute/path/to/refbound/.venv/bin/refbound",
      "args": ["--config", "/absolute/path/to/refbound.toml", "mcp"]
    }
  }
}
```

The SDK subprocess demonstration covers discovery, exact-version evidence, abstention, HTTPX constructor changes, and citation replay rejection. See the [M5 verification](docs/m5-verification.md) for the workflow and tested client versions.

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

Tests use synthetic repositories and run offline after dependencies are installed. See [M3 verification](docs/m3-verification.md) for evidence calibration and [M4 verification](docs/m4-verification.md) for static API safety, compatibility results and resource measurements.

- [Specification and evaluation protocol](SPEC.md)
- [Security requirements](SECURITY.md)
- [Brand guidelines](docs/brand.md)
- [Apache-2.0 license](LICENSE)
