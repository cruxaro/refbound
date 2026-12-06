<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/refbound-dark.svg">
  <img src="docs/assets/refbound.svg" width="300" alt="Refbound">
</picture>

**Evidence, bound to version.** Refbound retrieves citable documentation for an exact Python package version and compares static API declarations across releases.

## What Refbound solves

When documentation and installed code differ, Refbound resolves each request to one indexed version and immutable Git commit. It validates returned text against its original file and byte span. Compatibility reports identify structural changes and cite the before and after declarations.

## Installation

Use Python 3.12.16 and uv 0.13.13 in a private checkout. The v0.1.0 candidate was verified on macOS arm64 and Linux x86-64. Use the locked environment for provisioning and later offline operations.

```sh
uv sync --locked --python 3.12.16
uv run --locked --offline refbound --version
```

## Quickstart

This synthetic workflow creates two local Git snapshots and a temporary index. It requires no model assets or third-party corpus.

```sh
work=$(mktemp -d)
uv run --locked --offline python probes/m5_mcp.py "$work" --rounds 1
uv run --locked --offline refbound --db "$work/example.sqlite" doctor
uv run --locked --offline refbound --db "$work/example.sqlite" \
  query prism 'prism lamp glow' --version 2 --mode bm25
```

For your own corpus, ingest a specific local repo and ref with `ingest --repo … --repository namespace/name --ref … --package … --version …`. The CLI also provides `init`, `list`, `inspect`, `provision-model`, `build-vectors`, `build-api`, `query`, `compare`, `verify-citation`, `doctor`, and `mcp`. See [local ingestion and model preparation](docs/m5-verification.md#offline-workflow).

## Exact-version evidence query

Once the HTTPX index and pinned model files are prepared, run a hybrid query against one version. Explicit provisioning is the network step. The query runs locally on CPU.

```sh
uv run --locked --offline refbound --db "$httpx_index" --model-root "$model_root" \
  query httpx 'How can I disable a timeout for one request?' --version 0.28.1
```

The development policy can abstain. A missing version returns no evidence. BM25-only and other retrieval-only outputs are ranked candidates with sufficiency unassessed. To check a quote, save a citation object from `evidence[].occurrences[]` or an API endpoint's `evidence` and run the read-only verifier with the original version.

```sh
uv run --locked --offline refbound --db "$httpx_index" \
  verify-citation httpx --version 0.28.1 citation.json
```

## HTTPX compatibility example

With both API snapshots built from the approved commits, compare `httpx.Client`. Its `app` and `proxies` keywords were removed in the target signature. The same removals are present in `httpx.AsyncClient`. Each side cites its own source. Structural comparison works without inference models.

```sh
uv run --locked --offline refbound --db "$httpx_index" \
  compare httpx 0.27.2 0.28.1 httpx.Client
```

## MCP integration

The local server exposes `list_versions`, `query_evidence`, `compare_api`, and `verify_citation` over stdio. Its client cannot change the configured index or model paths. Copy the [example configuration](docs/refbound.example.toml) to an operator-managed location. Relative paths resolve from that file.

```sh
/absolute/path/to/refbound/.venv/bin/refbound --config /absolute/path/to/refbound.toml mcp
```

Codex supports an operator-managed `config.toml`. [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

```toml
[mcp_servers.refbound]
command = "/absolute/path/to/refbound/.venv/bin/refbound"
args = ["--config", "/absolute/path/to/refbound.toml", "mcp"]
```

For Claude Code, register the executable in the selected project. [Claude Code stdio configuration](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server)

```sh
claude mcp add --transport stdio --scope local refbound -- \
  /absolute/path/to/refbound/.venv/bin/refbound --config /absolute/path/to/refbound.toml mcp
```

For Cursor, use the project's `.cursor/mcp.json`. [Cursor MCP configuration](https://cursor.com/guides/coding-agent-mcp)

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

## Architecture

Immutable Git source enters one SQLite store. FTS5, sqlite-vec and exact symbols rank only within the resolved snapshot. Local ONNX inference reranks the resulting evidence candidates. Griffe builds a separate static Python API inventory. Markdown and API references use typed citation formats that preserve original bytes. [Architecture](docs/architecture.md), [Detailed contracts](SPEC.md)

## Reproducible results

The reviewed corpus scope is HTTPX 0.27.2 and 0.28.1 plus original synthetic cases. On the 42 source-authored structural cases, the candidate matched 42 expectations and verified 101 of 101 returned API citations. Those labels await independent human review. The 86 calibration cases and 43 frozen held-out cases are documented in the [evaluation protocol](docs/evaluation.md). Held-out results are pending. [Measurements and reproduction commands](docs/m6-verification.md)

## Security and limitations

MCP reads the configured database in read-only mode. A connected coding agent can retrieve indexed content and forward it under its own settings. Source text is untrusted even when its bytes verify. Static inventories can be incomplete. Signature checks establish facts about declarations and accepted call forms. They do not establish behavior, type compatibility, or general semantic entailment. [Security requirements](SECURITY.md), [Public-release readiness](docs/release-readiness.md)

## License

Original code, fixtures, and artwork use [Apache-2.0](LICENSE). Model rights, external corpus attribution and separately installed dependencies are described in [third-party notices](THIRD_PARTY_NOTICES.md). See the [release notes](docs/release-notes.md) and [contributing guide](CONTRIBUTING.md).
