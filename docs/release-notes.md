# Refbound v0.1.0

**Experimental software.** Evaluation labels were assistant-authored from pinned source material. Independent human review remains pending. The evidence policy is development-calibrated. Held-out evaluation has not been performed. Citation integrity does not establish semantic entailment. Static API comparison does not establish behavioral compatibility.

- Version-aware hybrid retrieval scopes lexical and vector search to an exact package version and immutable Git commit.
- Local CPU ONNX inference provides embeddings and cross-encoder reranking. The development evidence policy can abstain, and citation verification checks original bytes and version scope.
- Static Python API comparison reports changes to declarations across exact versions with source references.
- Four read-only MCP stdio tools expose version inventory, evidence queries, API comparison and citation verification.

The release passed 170 automated tests. Isolated installation checks cover Python 3.12.16 on macOS arm64 and Linux x86-64, with SQLite schema 1 and schema 2 supported. The verified external corpus is HTTPX 0.27.2 and 0.28.1.

The distributions contain no model or tokenizer assets. Refbound can provision the pinned embedding model. For reranking, supply the exact pinned Xenova files locally only if you are entitled to use them. The downloader for that conversion is disabled. Artifact integrity checks and offline inference remain in place.

[Experimental publication policy](https://github.com/orivstelq/refbound/blob/v0.1.0/docs/release-readiness.md) · [Frozen evaluation protocol](https://github.com/orivstelq/refbound/blob/v0.1.0/docs/evaluation.md) · [Third-party notices and model setup](https://github.com/orivstelq/refbound/blob/v0.1.0/THIRD_PARTY_NOTICES.md)
