# M4 verification

The approved private `main` baseline was `ae27cabf29904cc0f25e05380ef9e8b3ce2bdf21`. All 123 baseline tests passed before edits. The verification host was an Apple M2 with 8 GB RAM, Python 3.12.16, uv 0.13.13 and SQLite 3.54.1. The dependency manifest and lock are unchanged.

## Static analysis and storage

Griffe 2.4.1 loads only staged Python files from the exact Git commit. The loader disables inspection and external alias resolution, uses an empty extension set and ignores ambient Python source paths. Griffe's public `find_breaking_changes` compares isolated declared callable shapes. Refbound checks binding details explicitly, including required and optional parameters, positional slots, keyword-only parameters and variadic fallback. The analyzer fingerprint is `74eba4b33771c4aeef1fd79eee42e33127ae760f44a9f627f08e7b0e4b23d601`. Context7 returned a quota error. The integration was checked against the locked loader and comparison source and the primary documentation. [Griffe loading](https://mkdocstrings.github.io/griffe/guide/users/loading/), [Griffe compatibility](https://mkdocstrings.github.io/griffe/guide/users/checking/)

The existing immutable Git importer verifies commit, tree and selected blob identifiers. It rejects unsafe paths, symlinks, gitlinks and unsupported object forms. Working-tree edits are ignored. Source selection checks distribution metadata without running build tools. Only verified `.py` and `.pyi` data enters the temporary analysis directory. A neighboring `.py` supplies the runtime shape when both forms exist. Stub-only modules and local namespace portions are supported. The worker runs in isolated Python mode with a scoped environment, a 20-second default CPU and wall-time limit, and 12 MiB per output file. On Linux it also has a 1 GiB address-space limit. On macOS the input, inventory, file output and deadline bounds apply. Those controls limit work and do not constitute a security sandbox for native parser vulnerabilities.

Migration 002 adds `api_snapshots`, `api_files`, `api_symbols` and `api_locations`. These tables link original Python source and analyzer output to the existing Git snapshot and package. Markdown occurrences, FTS and vec0 tables keep their formats. Schema 1 remains usable. The first successful API build migrates and publishes in one transaction, or `init --api` prepares a fresh schema 2 store. Repeated builds reuse the published inventory. The storage tests inject a failure inside the first publication, observe schema 1 from a separate reader, check that no API table remains after rollback, and retry. They also verify a fresh schema 2 store.

`refbound:a1:` binds the original quote to the exact PEP 440 identity, Git repository and commit, source path, Git blob ID, source SHA-256, analyzer, symbol, span role, half-open byte range and one-based inclusive display lines. The verifier reconstructs the quote from stored immutable source and verifies the recorded location and attribution. Releases sharing a commit receive distinct logical citation IDs. An absent endpoint has an inventory-based absence basis and no citation. The existing Markdown `refbound:c1:` references remain valid. On a copy of the real M3 HTTPX index, a normal hybrid query still returned one verified evidence item with `SUFFICIENT_EVIDENCE` and the original policy fingerprint `955b983499d075197fa8412c0633c532dc312e23f8524d98704012560d61105d`.

## HTTPX source review and findings

Both commits already had approved documentation in the M2 review. For M4 the selected `httpx/` Python files were listed and reviewed for per-file license and notice markers at each immutable commit before analysis. No additional notices were found in the selected source. Both commits have the BSD-3-Clause license text with SHA-256 `4ec59d544f12b5f539a3a716fd321ac58ccd8030b465221f2c880200cdf28d8d`. The local corpus and index remained outside tracked files. Pydantic and FastAPI were outside this source review. [0.27.2 license](https://github.com/encode/httpx/blob/609df7ecc0f7cb10a1c998aa9c269bba77337c5f/LICENSE.md), [0.28.1 license](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/LICENSE.md), [M2 documentation review](m2-verification.md)

| Version | Immutable commit | Python files | Observed symbols | Completeness | Build |
| --- | --- | ---: | ---: | --- | ---: |
| 0.27.2 | `609df7ecc0f7cb10a1c998aa9c269bba77337c5f` | 24 | 1,046 | Partial | 894 ms |
| 0.28.1 | `26d48e0634e6ee9cdc0533996db289ce4b430177` | 23 | 1,027 | Partial | 858 ms |

Independent AST inspection of the two committed `httpx/_client.py` files confirmed the following callable shapes before comparison. Constructor evidence spans include the first body line to cover multi-line declarations.

| Public symbol | Old declaration | New declaration | Verified finding |
| --- | --- | --- | --- |
| `httpx.Client` | [Lines 628–653](https://github.com/encode/httpx/blob/609df7ecc0f7cb10a1c998aa9c269bba77337c5f/httpx/_client.py#L628-L653) | [Lines 639–662](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/httpx/_client.py#L639-L662) | `app` and `proxies` were removed, and the new signature has no `**kwargs` fallback. Both removals are breaking call-form changes. |
| `httpx.AsyncClient` | [Lines 1375–1400](https://github.com/encode/httpx/blob/609df7ecc0f7cb10a1c998aa9c269bba77337c5f/httpx/_client.py#L1375-L1400) | [Lines 1353–1376](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/httpx/_client.py#L1353-L1376) | The same two keyword forms were removed with no variadic fallback. |

Both constructors changed the `verify` annotation. The engine reports that as potentially breaking with type compatibility unproven. `Timeout`, `Limits`, `BasicAuth`, `Headers.get`, `Response.json`, `Client.close`, and `AsyncClient.aclose` are stable structural controls. `httpx.main` is conditional and the unobserved inherited `Client` member is unknown. The target changelog separately records both removals and was returned when optional migration documentation was requested. [HTTPX 0.28.0 changelog in the target commit](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/CHANGELOG.md#L13-L36)

## Structural benchmark

The benchmark has 28 original synthetic and 14 HTTPX cases. The expected labels and impacts were authored from the fixture definitions or immutable HTTPX source, before ranking or comparing outputs. They have no independent human review. No M3 calibration or held-out rows were used. Constructor and class-form queries for the same HTTPX source are related cases. Counts are checks of this benchmark and not estimates of ecosystem-wide classification accuracy.

| Measure | Synthetic | HTTPX |
| --- | ---: | ---: |
| Complete label/impact match per case | 28/28 | 14/14 |
| Expected label/impact rows observed, including controls | 32/32 | 22/22 |
| False breaking / missed breaking | 0 / 0 | 0 / 0 |
| False symbol removals | 0 | 0 |
| Unknown cases | 2/28 | 2/14 |
| Exact version and commit by endpoint | 56/56 | 28/28 |
| Re-verified API citations | 53/53 | 48/48 |
| Python files and observed symbols by snapshot | 3 / 28 each | 24 / 1,046 and 23 / 1,027 |
| Build latency by version | 256 ms / 274 ms | 894 ms / 858 ms |
| Comparison p50 / p95 | 1.79 / 2.52 ms | 4.00 / 7.35 ms |
| Parent / largest child peak RSS | 35.6 / 31.3 MiB | 42.4 / 46.2 MiB |
| SQLite file growth | 72 KiB | 2,328 KiB |

Each timed comparison opens a new connection in the same benchmark process. Citation reverification runs after each timed comparison. RSS is the Darwin process high-water mark, reported separately for the parent and the largest completed child. The HTTPX phase follows the synthetic phase in the same parent. Static coverage is the number of files and observations, alongside per-scope diagnostics. No complete runtime API denominator is available. Synthetic unknowns cover conditional definitions and dynamic exports. HTTPX unknowns cover a conditional export and an unobserved inherited member.

Structural comparison is intentionally conservative around runtime-generated exports, compiled modules, conditionals, inherited members, decorators with unknown effects and unsupported syntax. It does not establish behavior, type compatibility or rename relationships. The migration search uses identifiers from the symbol and observed signature changes and restricts paths to conventional migration, release or changelog names. Retrieved text remains untrusted and its sufficiency is unassessed.

## Reproduction

The locked gate passed with 141 tests, including all 123 baseline tests and 18 M4 cases. Run it after dependencies are provisioned.

```sh
uv lock --check
uv sync --locked --offline
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
git diff --check
```

Use the pinned HTTPX object store and schema 1 corpus index from the [HTTPX M2 setup](m2-verification.md) for the real-source run. The probe copies the input database before upgrading it. Omit both HTTPX options to run only the synthetic cases.

```sh
work=$(mktemp -d)
uv run --locked --offline python probes/m4_api.py "$work" \
  --httpx-index "$httpx_index" --httpx-repo "$httpx_repo" > "$work/results.json"

uv run --locked --offline refbound --db "$work/httpx.sqlite" \
  compare httpx 0.27.2 0.28.1 httpx.Client --migration-docs
uv run --locked --offline refbound --db "$work/httpx.sqlite" \
  compare httpx 0.27.2 0.28.1 httpx.AsyncClient
uv run --locked --offline refbound --db "$work/httpx.sqlite" --model-root "$model_root" \
  query httpx 'How can I disable a timeout for one request?' --version 0.28.1
```

Review source licenses and separate notices before constructing the real corpus. These read-only commands can be run against each approved commit in the local Git object store.

```sh
git -C "$httpx_repo" ls-tree -r --name-only "$commit" -- httpx
git -C "$httpx_repo" show "$commit:LICENSE.md" | shasum -a 256
git -C "$httpx_repo" grep -niE 'SPDX|copyright|licensed under|license notice|redistribution' \
  "$commit" -- 'httpx/*.py' 'httpx/*.pyi'
```

The test suite uses synthetic Git objects and includes import side-effect canaries, Git path and object rejection, isolated worker limits, citation tampering, cross-version replay prevention, deterministic rebuilds, and migration rollback. No HTTPX source, index, generated benchmark output or model artifact is committed.
