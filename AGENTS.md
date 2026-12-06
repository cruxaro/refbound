# Refbound engineering instructions

- Work only in this repository. Preserve existing changes. Keep the GitHub repository private.
- M2 covers exact version resolution, pinned local embeddings, vector activation, scoped hybrid retrieval and initial calibration measurements. Defer reranking, calibrated evidence judgments, API diffing, MCP tools and generation. Do not add placeholder modules.
- A request for a specific version must never silently return evidence from another version. Apply scope before ranking and validate provenance before returning evidence.
- Use Python 3.12, uv and the committed lockfile. Follow the architecture in [SPEC.md](SPEC.md) and security requirements in [SECURITY.md](SECURITY.md).
- Fetch library API documentation with Context7 when changing library integrations. Resolve the library ID first, then query the relevant API. If Context7 is unavailable, record the failure and verify against primary docs or the locked source.
- Keep data flow explicit. Use plain functions and frozen dataclasses when useful. Separate pure algorithms from database and model I/O. Explain invariants in comments. Propagate failures with context.
- Avoid unnecessary abstractions and dependencies. Do not use LangChain, LlamaIndex, FastAPI, Waybrace, Qdrant adapters or other deferred systems.
- Run the checks in [README.md](README.md). Record actual, reproducible measurements. Keep artifacts, datasets, credentials and local configuration out of Git.
- Use Apache-2.0 for original code. Track third-party licenses independently. Use no emojis in code, logs, CLI output or documentation. Use no em dashes or promotional language in the README.
