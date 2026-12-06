# Architecture

Refbound stores local evidence for immutable versions of Python distributions. It uses a single SQLite store and a stdio boundary for external clients.

1. **Ingest.** Select a local Git repository and ref. Read and verify immutable commit, tree and blob data through isolated Git commands. Parse original UTF-8 Markdown and atomically publish version bindings, snapshot occurrences and FTS rows. Identical chunks can share content storage without sharing version membership.
2. **Build vectors.** Verify explicitly provisioned model files. Compute reusable CPU embeddings from original chunk content. Activate a complete representation-specific sqlite-vec partition in one transaction.
3. **Query.** Resolve the exact version. Limit lexical, symbol and dense candidates to its snapshot. Fuse ranks deterministically, rerank a bounded set locally, then apply the configured development-calibrated evidence policy. Validate each span against the original bytes before returning it.
4. **Compare APIs.** Build a separate static Python inventory from verified Git blobs with locked Griffe. Disable code imports and dynamic inspection. Compare two exact endpoints and distinguish unresolved or incomplete inventories from established additions and removals.
5. **Verify.** Read immutable scope and source bytes through typed Markdown and API references. Cross-version references fail even when the text or commit is identical.
6. **Serve.** The CLI and four MCP tools use shared local operations. The MCP process opens the operator's database read-only, with one admission slot for inference and one for other reads. Model sessions initialize lazily. Native work may outlive a deadline until its current batch returns.

The database supports schemas 1 and 2. Queries keep Markdown and API storage logically separate. The MCP wire protocol, application payload schemas, SQLite schema and package version are independently versioned. [Specification](../SPEC.md), [Security requirements](../SECURITY.md)
