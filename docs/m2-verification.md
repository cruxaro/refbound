# M2 verification

Verified on December 5, 2026, using the Apple M2 MacBook Air with 8 GB RAM, CPython 3.12.16, uv 0.13.13, SQLite 3.54.1, and sqlite-vec 0.1.9. The private remote and clean local `main` matched the approved M1 commit `aa8d4494eb512b7a1cfc94792083416c6bdcf340`. All 48 baseline tests passed before changes.

## Correctness and release gate

The store remains on SQLite schema version 1 with migration `001.sql`. M2 uses the existing occurrence, FTS5, embedding, partition and coverage tables. Exact identifiers are scanned within the resolved snapshot under row, byte, and time limits. The existing index supports the scope lookup. Dense retrieval verifies the representation, exact partition coverage, embedding bytes and stored mappings before ranking. Source quotes are reconstructed from the original file after checking repository membership, Git blob ID, SHA-256, heading attribution and byte and line spans.

With the locked vec0 extension, the scoped `EXPLAIN QUERY PLAN` virtual table index detail was `0:3{___}___]Aa_`. Without the equality constraint it was `0:3{___}___`. SQLite reported a temporary ORDER BY step in both plans. The adversarial fixture placed the global top three BM25 and dense matches entirely in the wrong version. A one-candidate scoped run found the requested version in all modes. Dense cutoff ties are expanded within the configured budget and sorted by chunk digest. An unresolved tie returns `DENSE_CUTOFF_TIE` with empty evidence. BM25 keeps corpus-level statistics and applies the snapshot filter before the ranked cutoff.

The tests cover version and source conflicts, host markers, exact boundaries, safe FTS grammar, results independent of ingestion order, distinct chunk fusion, source occurrence attribution, corruption, configuration bounds, and offline lexical operation. Cache writes survive an interrupted build. A failure after vector insertion rolls back the partition and coverage, and a second reader still sees the previous committed state. The unrelated activated version remains usable.

Run the [local release checks](../README.md#development). In the restricted workspace `UV_NO_CACHE=1` avoids writes to the shared uv cache. A targeted reinstall of the editable Refbound package restored its import after a local editable-install failure. The existing environment and lockfile were kept. The release workflow provisions locked dependencies, then runs the code and synthetic tests offline without model downloads. The [commit-specific workflow](https://github.com/orivstelq/refbound/actions) is the release gate.

Context7 resolution for FastEmbed, ONNX Runtime, packaging, uv and sqlite-vec returned a monthly quota error. The integrations were checked against installed locked sources, the actual sqlite-vec plans and primary references. [uv lockfiles](https://docs.astral.sh/uv/concepts/projects/layout/#the-lockfile), [packaging markers](https://packaging.pypa.io/en/stable/markers.html), [FTS5](https://sqlite.org/fts5.html), [sqlite-vec partition keys](https://alexgarcia.xyz/sqlite-vec/features/vec0.html#partition-keys)

## Actual model integration

The explicitly provisioned artifact was Qdrant/bge-small-en-v1.5-onnx-Q at `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. All five files matched the M0 manifest, totaling 67,179,163 bytes. The model loaded with FastEmbed 0.9.1 and ONNX Runtime 1.32.0 using `CPUExecutionProvider`, one runtime thread and batches of eight. The representation fingerprint was `4f5c4f8e43017cb4f382d026e4053e48825967f2af200774fe88a35af825b102`.

The fingerprint covers the artifact and upstream revisions, weights, tokenizer and configuration digests, preprocessing, query and document prefixes, CLS pooling, L2 normalization, 384-dimensional float32 output and cosine distance. Both short and long inputs yielded validated 1,536-byte vectors. The long input triggered the 512-token right truncation policy. The tokenizer counts tokens with special tokens and the query prefix before applying truncation in the model. Ingestion and citation spans keep the full bytes. [Pinned artifact](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/tree/aa8f8b060edb00e03bfdd08813a2949946c8ba55), [upstream model card](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/README.md)

An offline CLI reactivation of the second synthetic snapshot reused all 15 embeddings. The offline hybrid query for `--dry-run` returned ranked, verified candidates in version 1.0, with one distinct symbol-channel match. Synthetic vector representations exist only in unit fixtures.

## Synthetic calibration

The handwritten cases in [the calibration probe](../probes/m2_retrieval.py) were authored before collecting rankings. Two snapshots contain 15 documents each, including unchanged text and version-specific wording. The set has 13 answerable and two unanswerable requests. Relevance grades are assigned by source document and apply to the single chunk in each fixture file. Quality metrics use the 13 answerable requests. Wrong-version counts and distinct-candidate means include all 15. Warm timing uses 75 lookups per variant with a shared initialized model. Cold timing uses one first query per fresh process over an existing index, with no filesystem cache flush. Timings start before database and model setup and after CLI and module imports.

| Variant | Recall@5 | MRR@10 | nDCG@10 | Wrong version | Mean distinct candidates | Warm p50 ms | Warm p95 ms | Cold ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.885 | 0.846 | 0.826 | 0/101 | 8.0 | 2.28 | 2.96 | 3.48 |
| Dense | 1.000 | 0.859 | 0.868 | 0/140 | 14.0 | 15.65 | 16.66 | 339.18 |
| BM25 and dense | 0.885 | 0.923 | 0.896 | 0/140 | 14.0 | 17.26 | 23.26 | 316.35 |
| Hybrid with symbols | 0.885 | 0.923 | 0.896 | 0/140 | 14.0 | 16.56 | 19.67 | 318.22 |

The cases produced the same three quality scores with and without the symbol channel. The indexed unanswerable case received 10 ranked candidates from each mode. The unavailable-version case returned none. M2 does not assess sufficiency. Weights remained at their prescribed defaults and the held-out set was unused.

| Synthetic snapshot | Chunks | Generated | Reused | Newly truncated | Build seconds | Chunks/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.0 | 15 | 15 | 0 | 1 | 3.335 | 4.50 |
| 2.0 | 15 | 4 | 11 | 0 | 0.077 | 195.89 |

The first build includes model loading. Chunks/s includes cache hits. One of 19 newly computed embeddings was truncated. The closed database was 3,428,352 bytes and the process peaked at 422,199,296 bytes RSS. These are small-fixture measurements with no claim about production throughput.

```sh
model_root=$(mktemp -d)
work=$(mktemp -d)
uv run --locked refbound --model-root "$model_root" provision-model
uv run --locked --offline python probes/m2_retrieval.py "$model_root" --database "$work/index.sqlite"
for variant in bm25 dense hybrid hybrid_symbols; do
  uv run --locked --offline python probes/m2_retrieval.py "$model_root" \
    --database "$work/index.sqlite" --cold "$variant"
done
uv run --locked --offline refbound --db "$work/index.sqlite" --model-root "$model_root" \
  query ridgepack 'What does --dry-run do when archiving?' --version 1.0 --limit 2
```

## Real corpus review

The six immutable trees from [M0](m0-verification.md#evaluation-corpus-candidates) were inventoried. The Pydantic documentation roots had 25 and 71 Markdown files. The HTTPX roots had 23 each, and the FastAPI English roots had 104 each. Pydantic and FastAPI remain outside this run pending review of their individual Markdown notices, attribution and linked assets.

For the two HTTPX commits, the local review enumerated the complete Markdown input set and checked notices and image references. The BSD-3-Clause repository license was retained. The shared `docs/code_of_conduct.md` adapts the PSF policy, whose source identifies CC BY-SA 3.0 and upstream attributions. The linked Wikimedia proxy diagram was identified as CC0. The temporary corpus kept an attribution record for both. Images, screenshots and badges were outside the text index. The importer retained Markdown link targets as source text. No third-party docs, models, index files or query logs were added to Git. [HTTPX license](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/LICENSE.md), [PSF policy](https://policies.python.org/python.org/code-of-conduct/), [Wikimedia asset](https://commons.wikimedia.org/wiki/File:Open_proxy_h2g2bob.svg)

### HTTPX text-only smoke test

The real-document run used the actual pinned model and a fresh temporary index. Vector build includes cache validation and activation. The first build includes model loading.

| Version | Immutable commit | Markdown files | Occurrences | Distinct chunks | Generated | Reused | Newly truncated | Ingest ms | Vector build s | Chunks/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.27.2 | `609df7ecc0f7cb10a1c998aa9c269bba77337c5f` | 29 | 737 | 596 | 596 | 0 | 17 | 637.12 | 128.85 | 4.63 |
| 0.28.1 | `26d48e0634e6ee9cdc0533996db289ce4b430177` | 29 | 740 | 597 | 33 | 564 | 5 | 638.84 | 4.15 | 143.75 |

There were 629 distinct chunks across both snapshots and 22 truncated inputs among 629 generated embeddings (3.50%). The closed database was 7,442,432 bytes and peak Python RSS across the smoke run was 502,677,504 bytes. The two queries below were each run once per version with the model already loaded. They returned 40 candidates and zero wrong-version candidates. The timeouts query ranked `docs/advanced/timeouts.md` first in both versions and the proxies query ranked `CHANGELOG.md` first. Observed warm lookup times ranged from 34.56 to 45.14 ms. These are unlabeled smoke checks, separate from the synthetic quality metrics.

For a repeat, use the model root provisioned above. Fetch only the two approved commits into a temporary bare repository, preserve their license and attribution beside the resulting index, then run the offline index and retrieval commands:

```sh
corpus_root=$(mktemp -d)
old=609df7ecc0f7cb10a1c998aa9c269bba77337c5f
new=26d48e0634e6ee9cdc0533996db289ce4b430177
git init --bare "$corpus_root/httpx.git"
git -C "$corpus_root/httpx.git" fetch --no-tags --depth=1 \
  https://github.com/encode/httpx.git "$old" "$new"
git -C "$corpus_root/httpx.git" show "$new:LICENSE.md" > "$corpus_root/HTTPX-LICENSE.md"
uv run --locked --offline refbound --db "$corpus_root/httpx.sqlite" init
for spec in "0.27.2:$old" "0.28.1:$new"; do
  version=${spec%%:*}
  commit=${spec#*:}
  uv run --locked --offline refbound --db "$corpus_root/httpx.sqlite" ingest \
    --repo "$corpus_root/httpx.git" --repository encode/httpx --ref "$commit" \
    --package httpx --version "$version"
  uv run --locked --offline refbound --db "$corpus_root/httpx.sqlite" --model-root "$model_root" \
    build-vectors httpx --version "$version"
  for question in 'How do I customize the four types of timeout?' 'What is the proxies argument?'; do
    uv run --locked --offline refbound --db "$corpus_root/httpx.sqlite" --model-root "$model_root" \
      query httpx "$question" --version "$version"
  done
done
uv run --locked --offline refbound --db "$corpus_root/httpx.sqlite" inspect
```

Database and process measurements used one Python process sharing one model, `time.perf_counter()` around each ingestion, activation, and query, and `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` on macOS. The CLI reproduction loads the model in each command that needs inference.

## Gate result

All 88 tests passed locally, including the 48 M0 and M1 tests. The lock check, offline sync, Ruff lint and format, strict mypy, and Git whitespace checks passed. The dependency manifest and lockfile are unchanged. M3 can begin with the verified retrieval interface. The labeled calibration set remains small and the Pydantic and FastAPI corpus review is still open.
