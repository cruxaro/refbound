# M0 verification

Measured on December 5, 2026, using a MacBook Air (Mac14,15), Apple M2 arm64, 8 CPU cores (4 performance and 4 efficiency), 8 GB RAM and macOS 27.2.1 (26B131). The host's default Python was 3.14.7. The probes used uv-managed CPython 3.12.16 and uv 0.13.13, provisioned in temporary directories. SQLite 3.54.1 came from the Python build. The installed project environment contained 285,512,232 logical file bytes (272.3 MiB), including dev dependencies and excluding symlink targets, the managed Python distribution, the uv cache and model files.

| Dependency | Verified version | Dependency | Verified version |
| --- | --- | --- | --- |
| FastEmbed | 0.9.1 | ONNX Runtime | 1.32.0 |
| sqlite-vec | 0.1.9 | Griffe | 2.4.1 |
| packaging | 26.4 | markdown-it-py | 4.3.0 |
| MCP Python SDK | 2.3.0 | pytest | 9.2.0 |
| Ruff | 0.17.6 | mypy | 2.4.1 |
| uv | 0.13.13 | uv_build | 0.13.13 |

## Probe results

| Check | Observed result |
| --- | --- |
| Python and uv | Managed Python installed and locked sync succeeded. Offline lock and environment checks passed. |
| FTS5 and extension loading | FTS5 created and searched. The sqlite-vec wheel loaded via `sqlite3`; extension loading was then disabled. |
| Vector similarity and scope | A partition-constrained `MATCH` with `k=1` returned the nearest row in the requested snapshot, even though an out-of-scope row had distance zero. An absent partition returned zero rows. |
| Atomic rollback | A foreign-key violation after successful metadata, FTS5 and vector writes triggered an explicit rollback. All three stores lost the transient rows. |
| Persistence | Reopening the temporary database preserved committed metadata and lexical/vector search results. Rolled-back rows stayed absent. |
| CPU inference | FastEmbed and ONNX Runtime ran natively on arm64 with `CPUExecutionProvider`. The embedding batch returned two finite 384-dimensional vectors. The reranker returned finite scores of 0.8276 and -11.3567 and placed the relevant fixture first. |
| Offline reuse | Provisioning into a new temporary directory and verifying the same files on a second run succeeded. Fresh model processes then ran under the network-restricted sandbox using those files with offline mode and explicit local model paths. |
| Static analysis | Griffe read a signature, a default, a return type and a docstring with dynamic inspection disabled. The synthetic module raises if executed, and it did not appear in `sys.modules`. |
| MCP stdio | An official SDK client launched a fixture subprocess, initialized the session and sent a ping over stdio. |
| Markdown and PEP 440 | Markdown tokens exposed source line ranges. Version normalization, exact prerelease matching and explicit range exclusion passed. With packaging 26.4, `SpecifierSet(">=1,<3").contains("2.0rc1")` returned true without a prerelease policy argument. |
| Local quality checks | pytest 4/4, Ruff lint and format checks, strict mypy, and offline uv lock and sync checks passed. The GitHub Actions workflow runs the same test and code checks on Linux without model downloads. |

## Model artifacts and measurements

| Model | ONNX bytes | Required files (bytes) | Cold to first | Warm median (min–max) | Peak process RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| BAAI/bge-small-en-v1.5 | 66,465,124 | 67,179,163 | 948.4 ms | 14.74 ms (14.53–14.96) | 272.6 MiB |
| Xenova/ms-marco-MiniLM-L-6-v2 | 90,992,115 | 91,705,702 | 295.5 ms | 11.41 ms (11.14–11.85) | 236.1 MiB |

These are fresh-process CPU measurements from one run per model after reprovisioning. Cold time starts after standard-library imports and includes artifact verification, inference imports, model loading and the first checked inference, with no OS page-cache flush. The first inference took 20.37 ms for embedding and 11.71 ms for reranking. Warm figures use 20 timed batches of two synthetic items with one runtime thread. `ru_maxrss` reports process high-water RSS in bytes on macOS. A separate earlier run returned cold times of 983.7 and 640.8 ms respectively. These measurements do not characterize a full retrieval pipeline or production workloads.

- **Embedding** FastEmbed's optimized Qdrant export is pinned to `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. The artifact card and base BAAI card specify MIT. [Pinned artifact](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/tree/aa8f8b060edb00e03bfdd08813a2949946c8ba55), [base model card](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/README.md)
- **Reranker** The Xenova ONNX conversion is pinned to `a09144355adeed5f58c8ed011d209bf8ee5a1fec`. The pinned card identifies the upstream model, whose card specifies Apache-2.0. FastEmbed 0.9.1 also classifies the conversion as Apache-2.0. The conversion repository lacks a standalone license or license card field at this revision. Confirm notice and redistribution obligations before bundling the conversion. [Pinned conversion](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/tree/a09144355adeed5f58c8ed011d209bf8ee5a1fec), [upstream license metadata](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/blob/233902d25c440f23af6f7d6e94d2946bac0bee0a/README.md)

The probe pins SHA-256 and byte size for each of ten files. It downloads only ONNX and tokenizer/config data. On the initial library API inspection, ONNX Runtime logged `Failed to persist telemetry device ID; using an in-memory identifier`. A fresh-process import with `ORT_DISABLE_TELEMETRY=1` produced no warning. The inference probe sets that variable before import, along with Hugging Face offline and telemetry controls. The no-telemetry requirement applies to future entry points as well.

After the [locked dependency setup](../README.md#development), provision the embedding with network access. Supply the verified local reranker files under the same model root as described in the [current model setup](../THIRD_PARTY_NOTICES.md#models-and-tokenizer-artifacts). Run the measurements offline.

```sh
model_root=$(mktemp -d)
uv run --locked --offline python probes/models.py embedding "$model_root" --provision
uv run --locked --offline python probes/models.py embedding "$model_root"
uv run --locked --offline python probes/models.py reranker "$model_root"
```

Here uv's `--offline` restricts dependency operations. The Python probe's `--provision` option explicitly downloads embedding artifacts. Its default measurement path verifies and reuses the local files. The reranker download used for the original M0 measurements is disabled in this release.

## Evaluation corpus candidates

Verified the documentation directories and repository license texts at these exact commits. Candidate tags intentionally span API changes. M0 did not import documentation, execute package code or distribute corpus assets. The [evaluation protocol](../SPEC.md#evaluation) requires per-file and asset notice checks before import.

| Package and version | Immutable commit | Documentation root | License text |
| --- | --- | --- | --- |
| Pydantic 1.10.15 | `5476a758c8ac59887dbfa3aa1c3481d0a0e20837` | `docs/` | [MIT](https://github.com/pydantic/pydantic/blob/5476a758c8ac59887dbfa3aa1c3481d0a0e20837/LICENSE) |
| Pydantic 2.7.4 | `1ab655a54c0defdc5a2a9b13bc90feb6fba78719` | `docs/` | [MIT](https://github.com/pydantic/pydantic/blob/1ab655a54c0defdc5a2a9b13bc90feb6fba78719/LICENSE) |
| HTTPX 0.27.2 | `609df7ecc0f7cb10a1c998aa9c269bba77337c5f` | `docs/` | [BSD-3-Clause](https://github.com/encode/httpx/blob/609df7ecc0f7cb10a1c998aa9c269bba77337c5f/LICENSE.md) |
| HTTPX 0.28.1 | `26d48e0634e6ee9cdc0533996db289ce4b430177` | `docs/` | [BSD-3-Clause](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/LICENSE.md) |
| FastAPI 0.99.1 | `dd4e78ca7b09abdf0d4646fe4697316c021a8b2e` | `docs/en/docs/` | [MIT](https://github.com/fastapi/fastapi/blob/dd4e78ca7b09abdf0d4646fe4697316c021a8b2e/LICENSE) |
| FastAPI 0.100.0 | `f8356d9fffcc728062cc4dbfc905882969bd5123` | `docs/en/docs/` | [MIT](https://github.com/fastapi/fastapi/blob/f8356d9fffcc728062cc4dbfc905882969bd5123/LICENSE) |

## Other verification and limits

- PyPI's exact project API returned HTTP 404 for `refbound`. This is preliminary package-name availability and does not confer trademark clearance or guarantee registration. GitHub returned HTTP 404 for the repository before creation. After creation, GitHub confirmed `orivstelq/refbound` had private visibility and `main` as its default branch.
- Context7 MCP returned `Monthly quota exceeded` when resolving libraries. The relevant APIs were checked against primary documentation and the installed locked packages. [SQLite Python API](https://docs.python.org/3.12/library/sqlite3.html), [sqlite-vec partition keys](https://alexgarcia.xyz/sqlite-vec/features/vec0.html#partition-key-columns), [Griffe loading](https://mkdocstrings.github.io/griffe/guide/users/loading/), [MCP transports](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/transports.md)
- Initial sandboxed GitHub requests failed DNS resolution. Authorized network calls verified the existing login and recovered the GitHub operations. The initial model timing wrapper reported `sysctl kern.clockrate: Operation not permitted` after both probes completed. Final figures use the probe's own monotonic timer and process RSS.
- The initial CI run failed because setup-uv reported `No bundled checksum for x86_64-unknown-linux-gnu-0.13.13`. CI now pins the publisher's SHA-256 for that Linux archive. [Published checksum](https://github.com/astral-sh/uv/releases/download/0.13.13/uv-x86_64-unknown-linux-gnu.tar.gz.sha256)
- The unqualified Qdrant ONNX repository name returned HTTP 401 during metadata lookup. The pinned Qdrant `-onnx-Q` repository is the actual built-in FastEmbed source. No model or runtime dependency was substituted.
- Strict-scope KNN is demonstrated on a synthetic fixture. Production leakage, ranking quality, growth across many versions, and abstention thresholds remain unmeasured. Ready to start M1 when authorized.
