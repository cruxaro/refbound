# M6 verification

The approved baseline was `129aea2c2f44f02c9558c572051d9130a72e8c4f` on the private `main` branch. The clean baseline passed 168 tests before edits. The candidate passed the locked local gate with 169 tests. The candidate uses Python 3.12.16 and uv 0.13.13. The lock change updates only Refbound's own version to 0.1.0. Existing SQLite schemas, model fingerprints, analyzer fingerprint, and M3 development policy are unchanged.

## Review and evaluation status

The earlier 86-case export has no reviewer decisions or attestation. The private, source-only review packet was regenerated from the frozen data and checked against the original manifests. It contains 86 calibration, 43 held-out retrieval, and 42 structural cases. The 171 blank decisions keep this gate closed. The review manifest digest is `0fb05711c370985f5800a526aa48ac56349423d300c351be834277d94cd6027f`. HTTPX Markdown anchors and declaration excerpts were taken from hash-verified Git blobs. Synthetic anchors were reconstructed from the original authored fixtures. Structural source context was selected using Python AST, without invoking Griffe's comparison outputs. The private packet includes the HTTPX license text.

```sh
review_root=$(mktemp -d)
uv run --locked --offline python probes/m6_review.py build "$review_root/packet" \
  --httpx-repo "$httpx_repo" --httpx-index "$httpx_index"
uv run --locked --offline python probes/m6_review.py check "$review_root/packet" \
  "$review_root/packet/decisions.template.jsonl"
```

The blank-template check exits 1, reports 171 unresolved cases, and leaves human attestation as a manual check. For adjudicated decisions, use a separate completed ledger. Held-out inference was not run. Earlier retrieval calibration metrics remain development measurements. [Frozen protocols and acceptance criteria](evaluation.md)

## Structural compatibility

The source-derived labels used in this rerun remain assistant-authored. The review packet independently shows the declaration spans used to judge them. For the HTTPX smoke checks, an independent AST reader converted both versions' constructor declaration shapes to Python `inspect.Signature` objects without importing HTTPX. Both `app` and `proxies` bind at 0.27.2 and fail to bind at 0.28.1 for `Client` and `AsyncClient`. Both also change the `verify` annotation. The conditional `httpx.main` and an unobserved inherited member stay unknown. Static inventories are partial for both releases. There is no complete runtime API coverage denominator.

| Measure | Synthetic | HTTPX |
| --- | ---: | ---: |
| Correct structural cases | 28/28 | 14/14 |
| False breaking / missed breaking / false removals | 0 / 0 / 0 | 0 / 0 / 0 |
| Unknown outcomes | 2/28 | 2/14 |
| Exact-version endpoints | 56/56 | 28/28 |
| Reverified API citations | 53/53 | 48/48 |
| Comparison p50 / p95 | 1.58 / 2.70 ms | 3.42 / 5.69 ms |

```sh
static_root=$(mktemp -d)
uv run --locked --offline python probes/m4_api.py "$static_root" \
  --httpx-index "$httpx_schema1_index" --httpx-repo "$httpx_repo"
```

## Security and supply chain

The audit date was 2026-12-05. Isolated `pip-audit` 2.10.1 checked all 71 public registry pins against PyPI advisories and reported no known vulnerabilities. The package list included the locked development entries and markers' platform-specific pins. uv 0.13.13 queried OSV for Python 3.12.16 on macOS arm64 and Linux x86-64. Both checks reported zero vulnerabilities and zero adverse statuses. The audit tooling was installed outside the project environment. This checks known Python package advisories. Native system components, previously unknown defects, and unreported supply-chain compromise have separate risk. [PyPA Advisory Database](https://github.com/pypa/advisory-database), [OSV](https://osv.dev/)

Gitleaks 8.30.1 scanned all reachable baseline Git history with redaction, with zero findings across seven commits. Its macOS arm64 release archive matched the official GitHub release asset digest `b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5`. A separate inventory screened tracked history for machine paths, unexpected large artifact types, models, local indexes and credentials. The final candidate report records the repeat scan and scans of unpacked distributions. [Gitleaks release](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)

The manual review covered isolated Git object reads and traversal checks, parameterized SQL, bounded FTS syntax, read-only SQLite with the verified extension path, schema and citation validation, artifact hashes, inspection-disabled Griffe, strict MCP schemas, response limits and native inference admission. HTTPS provisioning uses pinned artifact URLs and verifies file sizes and digests before use. Queries, API comparison and citation verification have no provisioning path. The project does not treat document warnings as an authentication or sandbox boundary.

The stdio byte reader previously substituted replacement characters for malformed UTF-8 before handing frames to the SDK. It now rejects those frames as malformed and preserves strict quote semantics. A subprocess regression sends invalid UTF-8 followed by a valid initialization and checks that the invalid frame receives no successful response. CI still uses SHA-pinned actions and a pinned uv installer checksum. Checkout now runs with read-only contents access and credential persistence disabled. No unresolved confirmed release-blocking security defect was found in the reviewed scope.

```sh
uv audit --locked --python-version 3.12.16 --python-platform aarch64-apple-darwin --output-format json
uv audit --locked --python-version 3.12.16 --python-platform x86_64-unknown-linux-gnu --output-format json
gitleaks git . --log-opts='--all --full-history' --redact=100 --report-format=json
```

## Repeated use and scope isolation

These measurements used an Apple M2 with 8 GB RAM. The 151-call synthetic run exercised inventory, static comparison and citation verification without loading models. The 64-call HTTPX run loaded each pinned model once and included 15 repeated warm queries. No held-out query was included. The SQLite main file hash matched before and after each repeated-use run. Both runs observed server finalization after EOF.

| Measure | 151 synthetic calls | 64 HTTPX calls |
| --- | ---: | ---: |
| Initialization | 423.17 ms | 514.99 ms |
| Cold evidence query | n/a | 3,475.39 ms |
| Warm evidence p50 / p95 | n/a | 1,925.97 / 2,396.23 ms |
| Verified citation p50 / p95 | 4.82 / 16.19 ms | 5.38 / 19.62 ms |
| Peak server RSS | 74.7 MiB | 540.8 MiB |
| Sampled RSS after mixed rounds | 67.8 to 73.5 MiB | 203.8 to 528.1 MiB |
| Embedding / reranker initialization | 0 / 0 | 1 / 1 |
| Shutdown | 77.78 ms | 165.56 ms |

A separate official-client acceptance probe queried the existing timeout question at both HTTPX pins, verified both accepted quotes, and observed zero wrong-version citations out of two. The tests cover unavailable versions, input errors, replay rejection, timeout, cancellation, and fail-closed behavior with missing artifacts. A stalled native library may require terminating its process. The RSS samples do not establish long-duration behavior or retrieval quality.

```sh
synthetic=$(mktemp -d)
uv run --locked --offline python probes/m5_mcp.py "$synthetic" --rounds 50
actual=$(mktemp -d)
uv run --locked --offline python probes/m5_mcp.py "$actual" \
  --httpx-index "$httpx_index" --model-root "$model_root" --rounds 15
```

## Packaging and publication

The macOS arm64 clean environment used hash-locked wheels from a separately provisioned cache. The candidate builds a wheel from the source distribution. The package check runs outside the checkout, tests both archive inventories and the installed console entry point, creates a schema 1 index, ingests two original Git snapshots, verifies Markdown and API citations, migrates to schema 2, compares signatures and calls the official MCP client. The first Linux workflow passed the tests and exposed a missing requirement-cache entry in the isolated offline installation. CI now provisions the exported hash-locked requirements before the offline tests, then installs and verifies the candidate in a fresh Linux x86-64 environment. Windows was outside this verification.

```sh
uv lock --check
uv sync --locked --offline
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
git diff --check

scratch=$(mktemp -d)
uv export --locked --no-dev --no-emit-project --output-file "$scratch/requirements.txt"
uv build --offline --out-dir "$scratch/dist"
uv export --locked --no-dev --format cyclonedx1.5 --output-file "$scratch/dist/refbound-0.1.0.cdx.json"
uv venv --offline --python 3.12.16 "$scratch/venv"
python="$scratch/venv/bin/python"
uv pip sync --offline --require-hashes --python "$python" "$scratch/requirements.txt"
uv pip install --offline --no-deps --python "$python" "$scratch"/dist/*.whl
probe="$PWD/probes/m6_package.py"
(cd "$scratch" && "$python" "$probe" "$scratch/install-check" --dist "$scratch/dist")
(cd "$scratch/dist" && shasum -a 256 refbound-0.1.0* > SHA256SUMS)
```

The source distribution includes the required metadata, original source and logo assets. Both package formats carry Apache-2.0 and the third-party notice inventory. They exclude model files, corpora, indexes, caches, personal configuration and the review packet. See the [license inventory](../THIRD_PARTY_NOTICES.md). Context7 returned its quota error when checking uv packaging tooling. Build behavior was verified against the installed tool and primary documentation. [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/)

The preliminary exact-name check saw PyPI return HTTP 404 and GitHub return a public repository named RefBound. A public-index exact-name search on registry domains yielded no reliable matching mark. USPTO's direct search required an interactive result that could not be verified in this session. WIPO presented a verification challenge. These observations are not registry clearance. [GitHub collision](https://github.com/leecdiang/RefBound), [PyPI name endpoint](https://pypi.org/pypi/refbound/json), [USPTO](https://www.uspto.gov/trademarks/search), [WIPO](https://branddb.wipo.int/)

The private M6 candidate recorded a public release **NO_GO** under the policy at that time. Its report records the candidate commit, CI, and artifact checksums. See the separately authorized [experimental publication policy](release-readiness.md) for the current release scope.
