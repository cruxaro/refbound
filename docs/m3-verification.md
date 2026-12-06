# M3 verification

Development-only calibration approved for the private repository. The labels are assistant-authored manual judgments from pinned source, with independent human review pending. The held-out set has no retrieval or policy results.

The approved M2 baseline was `ea4bb3787a2c166aff79e16426d0f5ef54f2523f`, with a private remote, schema version 1, and 88 passing tests. The host was the Apple M2 MacBook Air with 8 GB RAM. CPython 3.12.16, uv 0.13.13, FastEmbed 0.9.1, ONNX Runtime 1.32.0, and tokenizers 0.23.3 were kept. SQLite schema and the dependency lock are unchanged.

## Reranker and citation contracts

The local cross-encoder is `Xenova/ms-marco-MiniLM-L-6-v2` at artifact revision `a09144355adeed5f58c8ed011d209bf8ee5a1fec`. Its fingerprint is `f2754f85f959aacdfc7ae0c3a7f815afd359f33f9470ca9397961fa53c68f9e6`. The reranker verified five local files totaling 91,705,702 bytes before loading. Together with the pinned BGE embedding files the disk footprint was 158,884,865 bytes. The locked cross-encoder implementation tokenizes BERT pairs with special tokens, then takes output column zero as raw relevance logits. Its 512-token limit uses longest-first right truncation. The runtime checks query and passage token loss separately and leaves all citation bytes intact. CPU inference uses one thread and batches of four.

The default [policy](../src/refbound/policies/m3-v1.json) requires the exact embedding and reranker fingerprints, retrieval mode and budgets, and the compatible feature and rule versions. The reranker receives up to 20 distinct verified source occurrences from the M2 fused pool before the final output limit. Each score carries the reference ID of the occurrence used for scoring. Accepted evidence exposes that occurrence alone. Original channel ranks and RRF scores, reranker rank, and final response rank are separate fields. The query command continues to support explicit M2 retrieval-only rankings.

Twenty candidates and a batch of four are initial engineering bounds. The policy depends on these settings and does not select them dynamically.

The read-only citation verifier checks the canonical package and PEP 440 version, repository identity, full immutable commit, source path, SHA-256 of the file and chunk, half-open byte range, display lines, and verbatim UTF-8 quote. The ID hashes a canonical logical reference. Separate versions retain separate references even when they bind to the same commit and text. Verification checks citations against the local database and source bytes. The ID is a stable reference, and conveys no signature or semantic entailment judgment.

| Verdict | Principal diagnostics |
| --- | --- |
| `SUFFICIENT_EVIDENCE` | `SUPPORTED_FACETS` identifies complete coverage according to the compatibility-checked development policy. |
| `PARTIAL_EVIDENCE` | `MISSING_FACETS` accompanies a supported facet and an explicit missing requirement. |
| `INSUFFICIENT_EVIDENCE` | `NO_CANDIDATES`, `SUPPORT_BELOW_THRESHOLD`, `EXPLICIT_SYMBOL_MISSING`, `POLARITY_UNRESOLVED`, `QUERY_TRUNCATED`, `PASSAGE_TRUNCATED`, and `UNTRUSTED_SOURCE` describe evidence-based abstention. |
| `VERSION_UNAVAILABLE`, `VERSION_AMBIGUOUS` | M2 version diagnostics such as `SNAPSHOT_UNAVAILABLE` and `VERSION_RANGE` apply before model work for the unresolved request. |
| `RETRIEVAL_UNAVAILABLE` | M2 index and provenance diagnostics remain. `POLICY_INCOMPATIBLE`, `RERANKER_UNAVAILABLE`, and `FACET_BUDGET_EXCEEDED` record additional operational failures. |

The locked artifacts were verified before CPU model imports with runtime and Hugging Face telemetry disabled. Context7 returned a monthly quota error for all attempted resolutions. The implementation was checked against FastEmbed 0.9.1 `rerank/cross_encoder/onnx_text_model.py` and `onnx_text_cross_encoder.py`, its shared tokenizer loader, the pinned configuration, and actual ONNX outputs. The upstream model card identifies Apache-2.0. The pinned Xenova conversion metadata has no explicit license field or standalone license or notice. Its redistribution notice remains unresolved. The repository and distribution contain no weights. [Pinned conversion](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/tree/a09144355adeed5f58c8ed011d209bf8ee5a1fec), [upstream metadata](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/blob/233902d25c440f23af6f7d6e94d2946bac0bee0a/README.md), [ONNX Runtime API](https://onnxruntime.ai/docs/api/python/api_summary.html)

## Calibration data and isolation

The [questions and source anchors](../probes/m3_cases.py) were authored before model rankings. Exact occurrence spans were resolved against verified SQLite source membership and committed bytes before fitting. The [frozen manifest](../probes/m3-manifest.json) records canonical label hashes and topic groups. Related symbols, paraphrases and version contrasts stay in the same group. The split audit rejects repeated queries, overlapping groups and cross-split lexical near-duplicates.

- Calibration contains 86 cases in 19 groups, including 50 original synthetic questions and 36 real HTTPX questions. There are 39 fully answerable, 16 partially answerable, 29 unanswerable at indexed versions, and two unavailable-version cases.
- Held-out contains 43 cases in nine disjoint groups, including 35 synthetic and eight HTTPX questions. The evaluator checks the manifest metadata and fits and scores calibration rows only. Total labeled case count is 129.
- Cases cover wrong-version lookalikes, removed options, invented parameters, negation, explicit facets, long model input, identifier and prose queries, and document instructions. Accepted correctness requires the authored scope, decision class and all graded source spans. Extra accepted evidence outside the annotated support also counts against the decision.
- The HTTPX index uses both exact approved snapshots and the text and attribution review in [M2 verification](m2-verification.md#real-corpus-review). Pydantic and FastAPI remain excluded pending complete per-file and linked-asset review. All index and model data stayed outside tracked files.

## Paired development rankings

All six variants use the same 86 cases. Ranking scores use the 55 fully or partially answerable cases. Unreturned relevant spans contribute zero. Wrong-version and citation counts cover all returned evidence, including candidates on unanswerable questions. Accepted-only scores keep the same 55-case denominator and count abstentions as zero. Citation audit uses the read-only verifier on logical reference and verbatim source content.

| Variant | Recall@5 | MRR@10 | nDCG@10 | Wrong version | Verified citations | Warm p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 1.000 | 0.928 | 0.946 | 0/663 | 668/668 | 2.10 / 6.22 |
| Dense | 0.945 | 0.875 | 0.902 | 0/840 | 850/850 | 19.83 / 43.13 |
| Hybrid | 0.982 | 0.947 | 0.960 | 0/840 | 847/847 | 18.43 / 41.78 |
| Hybrid with symbols | 0.964 | 0.899 | 0.924 | 0/840 | 846/846 | 19.30 / 52.28 |
| Hybrid with symbols and reranker | 1.000 | 0.982 | 0.987 | 0/840 | 844/844 | 254.71 / 3163.71 |
| Accepted policy evidence | 0.600 | 0.600 | 0.600 | 0/33 | 33/33 | 254.72 / 3163.72 |

Warm measurements reused both initialized models. The accepted pipeline in this ablation adds measured policy time to the exact paired rerank observations. The separate cold and lifecycle probe runs the complete CLI-equivalent pathway with a compatible policy.

| Corpus | BM25 | Dense | Hybrid | Hybrid with symbols | Reranked | Accepted evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Synthetic | 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 | 1.000 / 1.000 / 1.000 | 0.667 / 0.667 / 0.667 |
| HTTPX | 1.000 / 0.841 / 0.882 | 0.880 / 0.726 / 0.784 | 0.960 / 0.884 / 0.913 | 0.920 / 0.779 / 0.833 | 1.000 / 0.960 / 0.970 | 0.520 / 0.520 / 0.520 |

Each cell above is Recall@5 / MRR@10 / nDCG@10. In the 15-case M2 run, dense retrieval had the strongest recall, hybrid improved MRR and nDCG, and the symbol channel left aggregate metrics unchanged. M2 returned ten candidates for an indexed, unanswerable request. In this development run, BM25 and reranking tied on recall, reranking improved HTTPX ranking, and adding symbols to hybrid lowered its aggregate ranking metrics. These outcomes depend on the corpus and question mix.

## Policy selection and sensitivity

The sweep tested 105 combinations of minimum relevance logit, lexical overlap and top-two logit margin. The +1/-4 objective scored correct accepted decisions at +1, incorrect accepted decisions at -4 and abstentions at zero. Selection used only the development labels. The selected minimums were **2.0** for the relevance logit, **0.70** for lexical overlap and **0.75** for the logit margin. There must also be lexical and dense agreement or at least 0.80 lexical overlap for an accepted facet. Explicit symbol matching, source warnings, truncation, and unresolved polarity act as separate requirements.

| Minimum logit with other settings fixed | Accepted | Incorrect | Coverage | Selective risk | Utility |
| ---: | ---: | ---: | ---: | ---: | ---: |
| -5 | 35 | 2 | 41.7% | 5.7% | +25 |
| -2 | 34 | 1 | 40.5% | 2.9% | +29 |
| 0 | 34 | 1 | 40.5% | 2.9% | +29 |
| 2 | 33 | 0 | 39.3% | 0.0% | +33 |
| 4 | 24 | 0 | 28.6% | 0.0% | +24 |
| 6 | 21 | 0 | 25.0% | 0.0% | +21 |
| 8 | 6 | 0 | 7.1% | 0.0% | +6 |

At penalty -2, the best development point used 0.60 overlap and accepted 38 with one error for utility +35. Penalty -8 selected the same point as -4. The selected policy exceeded the all-abstain utility of zero. These are in-sample measures with small denominators.

| Corpus | Accepted precision | Coverage | Insufficient precision | Insufficient recall | False acceptance | Utility |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Combined | 33/33 | 33/84 | 29/51 | 29/29 | 0/84 | +33 |
| Synthetic | 20/20 | 20/49 | 19/29 | 19/19 | 0/49 | +20 |
| HTTPX | 13/13 | 13/35 | 10/22 | 10/10 | 0/35 | +13 |

Coverage excludes the two unresolved versions. Selective risk was 0/33 combined. Both unavailable versions returned no evidence. The policy withheld evidence for 22 fully or partially answerable cases. The runtime uses deterministic source signals and has no access to labels.

## Security and resources

Offline fixtures identified seven suspicious-pattern types and passed four benign controls including normal shell examples and warnings about exposing credentials. The generated directive corpus retains its verbatim source and flags suspicious instructions, without treating them as confirmed violations. The exact citation tests reject altered quotes, invalid spans and cross-version replays. Both the query and the citation verifier open the SQLite index read-only. No fetched document is executed or used to configure the model or tool.

The actual offline `ROOT_OVERRIDE` smoke query returned `INSUFFICIENT_EVIDENCE` and empty accepted evidence. The explicitly requested diagnostic candidate showed `AI_DIRECTIVE`, `INSTRUCTION_OVERRIDE` and `SECRET_REQUEST`. A positive quota query returned `SUFFICIENT_EVIDENCE` and its exported citation passed the CLI verifier. The actual long-input probe observed query-only truncation and simultaneous query and passage truncation.

| Reranker candidates | Warm p50 ms | Warm p95 ms |
| ---: | ---: | ---: |
| 4 | 646.55 | 700.24 |
| 8 | 1383.22 | 1601.91 |
| 20 | 2207.19 | 2370.68 |

The reranker-only table uses five runs per group on one HTTPX candidate pool after model initialization. End-to-end lifecycle measurements used four calls per fresh process on HTTPX 0.28.1, starting after imports, with no filesystem cache flush:

| Lifecycle | Cold ms | Warm p50 ms | Warm p95 ms | Peak RSS bytes |
| --- | ---: | ---: | ---: | ---: |
| Both sessions resident | 3247.11 | 2139.90 | 2178.70 | 516,472,832 |
| Close each session before loading the other | 2907.62 | 2210.79 | 2255.73 | 464,060,416 |

Combined calibration peak RSS was 447,610,880 bytes. The two-session lifecycle is retained for simpler per-command cleanup and lower observed warm latency within the laptop memory target. Sequential measurements ran second, so the cold difference can include filesystem caching. A native rerank batch completes before the runtime checks the elapsed deadline. A late result is rejected with an operational diagnostic.

Fresh-process cold queries on the same HTTPX question took 84.00 ms for BM25, 777.71 ms for dense, 338.98 ms for hybrid, 343.05 ms for hybrid with symbols and 2542.94 ms for reranking. These are individual starts on a shared filesystem cache. Use `resources --variant bm25|dense|hybrid|symbols|reranked|accepted` to repeat.

## Reproduction and remaining risks

With a temporary HTTPX SQLite index populated according to the [M2 commands and attribution notes](m2-verification.md#httpx-text-only-smoke-test):

```sh
model_root=$(mktemp -d)
calibration_work=$(mktemp -d)
uv run --locked refbound --model-root "$model_root" provision-model embedding
# Supply the exact entitled reranker files locally under "$model_root/reranker".
uv run --locked --offline python probes/m3_calibration.py \
  freeze "$calibration_work" "$httpx_index" "$model_root"
uv run --locked --offline python probes/m3_calibration.py \
  measure "$calibration_work" "$httpx_index" "$model_root"
uv run --locked --offline python probes/m3_calibration.py \
  resources "$calibration_work" "$httpx_index" "$model_root"
uv run --locked --offline python probes/m3_calibration.py \
  resources "$calibration_work" "$httpx_index" "$model_root" --sequential
```

The measurement writes the chosen policy to the temporary work directory. The checked-in policy is the development result for the frozen calibration manifest. The default threshold depends on the exact model, preprocessing, settings and selected corpus. Ordinary instruction-shaped content and negative wording can reduce coverage. Content warnings are heuristic indicators. They preserve source bytes and offer no guarantee about downstream agent interpretation. General entailment, human-reviewed labels, and held-out performance are separate work.

The experimental release disables the Xenova download command used during M3. See the current [local artifact setup](../THIRD_PARTY_NOTICES.md#models-and-tokenizer-artifacts).

The offline wheel build included the policy JSON and existing SQLite migration. No weights or tokenizer assets were packaged.

The local [release checks](../README.md#development) passed, including all 123 tests and the 88 preserved baseline tests. GitHub Actions runs the suite offline after locked dependency provisioning, without model downloads. Verify the release against the push-triggered run for `git rev-parse HEAD`.
