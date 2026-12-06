# M5 verification

The private `main` baseline was `4925666799e9e0449c797aea7b13bc1856c62da0`. All 141 baseline tests passed before editing. Verification used an Apple M2 with 8 GB RAM, Python 3.12.16, uv 0.13.13, and the locked MCP Python SDK 2.3.0. The dependency lock, SQLite schemas, M4 analyzer fingerprint, model fingerprints and M3 policy are unchanged. The frozen held-out split was outside this work.

## Protocol and clients

Context7 library resolution returned HTTP 429 with a monthly quota error. The locked SDK's `server/lowlevel/server.py`, `server/stdio.py`, `server/runner.py`, and `client/client.py` establish the low-level handler, transport and lifetime contracts. The official SDK subprocess tests discovered exactly four tools and exchanged structured responses over `2026-07-28` and handshake-era `2025-11-25`. The tests parse text responses as JSON and compare them with `structuredContent`. [Locked SDK distribution](https://pypi.org/project/mcp/2.3.0/), [Official low-level SDK guide](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/advanced/low-level-server.md)

The README launch commands for direct invocation, Codex, Claude Code and Cursor were checked with the official SDK. The named client forms were verified against their documentation. Codex CLI 0.172.0 also discovered all four tools through its app-server and called `list_versions`, returning both exact HTTPX commits. The test used temporary state and an ephemeral thread, with no model turn and a loopback-only placeholder provider. No global coding-agent settings were changed. Claude Code and Cursor were checked as launch examples and were outside the native client call tests. [Codex](https://learn.chatgpt.com/docs/extend/mcp?surface=cli), [Claude Code](https://code.claude.com/docs/en/mcp#option-3-add-a-local-stdio-server), [Cursor](https://cursor.com/guides/coding-agent-mcp)

## Offline workflow

Use the approved [HTTPX source and license review](m4-verification.md). Obtain the two immutable objects in a local Git object store and prepare the pinned models using the [current artifact instructions](../THIRD_PARTY_NOTICES.md#models-and-tokenizer-artifacts). Keep these resources and the database in an operator-managed temporary directory. The following creates a fresh schema 1 index and upgrades it to schema 2 when the first API inventory publishes.

```sh
work=$(mktemp -d)
db="$work/httpx.sqlite"
uv run --locked --offline refbound --db "$db" init
for pair in \
  0.27.2:609df7ecc0f7cb10a1c998aa9c269bba77337c5f \
  0.28.1:26d48e0634e6ee9cdc0533996db289ce4b430177
do
  pin=${pair%%:*}
  commit=${pair#*:}
  uv run --locked --offline refbound --db "$db" ingest \
    --repo "$httpx_repo" --repository encode/httpx --ref "$commit" --package httpx --version "$pin"
  uv run --locked --offline refbound --db "$db" --model-root "$model_root" build-vectors httpx --version "$pin"
  uv run --locked --offline refbound --db "$db" build-api httpx \
    --version "$pin" --repo "$httpx_repo" --import-package httpx
done
uv run --locked --offline refbound --db "$db" --model-root "$model_root" doctor
uv run --locked --offline python probes/m5_mcp.py "$work" --httpx-index "$db" --model-root "$model_root"
```

The 0.27.2 and 0.28.1 HTTPX partitions had 596 and 597 covered chunks. The second build reused embeddings for 564 of its chunks. The official SDK probe discovers tools, lists bindings, and sends a 0.28.1 timeout query that returns `SUFFICIENT_EVIDENCE` with the unchanged development policy. The unavailable 999.0 version produces `VERSION_UNAVAILABLE`. An unrelated query produces `INSUFFICIENT_EVIDENCE` with no accepted evidence. The comparison reports both `app` and `proxies` removals for `httpx.Client`. The client verifies an exported Markdown citation at 0.28.1, rejects it at 0.27.2 and observes server finalization after EOF. The evidence query and structural comparison payloads matched equivalent CLI requests. The input SQLite main file hash matched before and after the probe.

The synthetic probe creates two commits with original Prism lamp documentation and Python declarations. It performs 55 SDK calls against the throwaway index, including cursor-free inventory, static comparison, and API citation verification and replay rejection. It requires no model artifacts or third-party content. The test suite separately exercises accepted evidence, abstention, exact-version isolation and CLI parity with deterministic inference substitutes.

```sh
synthetic=$(mktemp -d)
uv run --locked --offline python probes/m5_mcp.py "$synthetic"
uv run --locked --offline pytest tests/test_m5_mcp.py
```

## Measurements

Timings are elapsed milliseconds and represent these workload samples only. The separate actual-model run made 24 calls, with one cold and five warm answerable queries. Spawn measures SDK subprocess setup. Initialization includes process import and protocol negotiation. Serialization measures a local round trip of the SDK result in its dual text and structured forms. Tool times include transport and decoding. RSS is reported in MiB. The peak is the server's Darwin high-water mark. Sampled RSS comes from `ps` after mixed rounds and is distinct from peak RSS.

| Measure | 55 synthetic calls | 24 HTTPX calls |
| --- | ---: | ---: |
| Spawn / initialization / tool discovery | 12.10 / 434.98 / 1.60 ms | 7.74 / 360.04 / 1.50 ms |
| Cold evidence query | n/a | 2,994.23 ms |
| Warm evidence p50 / p95 | n/a | 1,838.57 / 2,039.74 ms |
| Inventory p50 / p95 | 3.50 / 12.33 ms | 4.50 / 8.69 ms |
| Comparison p50 / p95 | 3.58 / 8.53 ms | 8.01 / 50.94 ms |
| Citation verification p50 / p95 | 5.27 / 23.26 ms | 5.22 / 6.62 ms |
| Serialization round trip p50 / p95 | 0.037 / 0.134 ms | 0.058 / 0.186 ms |
| End-to-end CLI comparison | 138.77 ms | 185.79 ms |
| End-to-end cold CLI evidence query | n/a | 3,318.25 ms |
| Peak RSS | 75.7 MiB | 535.3 MiB |
| Post-round sampled RSS range | 63.6–75.5 MiB | 342.9–534.4 MiB |
| Embedding / reranker loads | 0 / 0 | 1 / 1 |
| Shutdown with finalizers observed | 77.92 ms | 133.17 ms |

The RSS samples do not establish long-duration leak behavior. The short warm workload measures reuse and latency. It does not estimate quality or recalibrate the M3 policy.

## Failure handling and release gate

The integration tests exercise malformed messages and oversized frames, rejected tool inputs and unknown tool names, model and policy faults, warning-based abstention, citation tampering and cross-version replay, path injection, read-only SQL and stable database hashes. A synthetic native batch continues briefly past a request timeout or client cancellation. The occupied inference slot rejects another inference call while serving inventory concurrently. The next query succeeds after that batch returns, with no late evidence sent for the timed-out request. Intake and output are bounded at 512 KiB per input frame and about 512 KiB per dual-format tool payload before the JSON-RPC envelope. SIGTERM and EOF tests verify idle shutdown. A native execution that does not return may need the client to terminate the process. Platform coverage is macOS and Linux; Windows stdio was outside verification.

The local release gate passed all 168 tests, including 27 M5 cases. CI runs offline after locked dependencies are available.

```sh
uv lock --check
uv sync --locked --offline
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
git diff --check
```

The offline wheel was installed to a temporary target. The installed distribution contained both migrations, the existing calibration policy, the MCP server module, and the `refbound` console entry point. The official client discovered all four tools from the wheel and called the version inventory. No model weights were packaged.

```sh
wheel_work=$(mktemp -d)
uv build --offline --wheel --out-dir "$wheel_work/dist"
uv pip install --offline --no-deps --target "$wheel_work/install" "$wheel_work"/dist/*.whl
PYTHONPATH="$wheel_work/install" .venv/bin/python -m refbound --version
```

Independent human review remains a prerequisite for M6's held-out evaluation. The current policy is development-only. Prompt-like source warnings are heuristics. A downstream agent controls its own disclosures and its handling of retrieved content.
