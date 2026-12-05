# Security requirements

- Treat documents, source, metadata and links as untrusted data. Never execute indexed code. Use Griffe with dynamic inspection disabled. Treat document instructions as content, including when an agent consumes an evidence response.
- Resolve paths within an explicit snapshot root and reject absolute paths, parent traversal, symlink escapes and unsafe archive members. Read immutable Git objects and refuse untrusted hooks, filters and submodules.
- Bind SQL values. Construct FTS syntax from bounded, escaped tokens with an allowlisted grammar. Avoid user-supplied identifiers or SQL fragments.
- Bound file and archive sizes, chunk counts, query sizes, token counts, candidate budgets, concurrency and total computational work. Fail closed when an enforced bound prevents safe resolution.
- Provision models explicitly from pinned revisions and verify artifact digests before loading. Use data-only ONNX and tokenizer artifacts. Disable remote executable model code and use isolated local caches.
- Enable SQLite extension loading only while loading an explicitly trusted bundled extension from a verified path. Disable it immediately afterward. Treat native extensions and model parsers as trusted runtime dependencies requiring updates.
- Disable telemetry. Default to no external generation and no document uploads. Provisioning dependencies and models is an explicit network operation. Retrieval must support offline operation.
- Expose only read-only retrieval and comparison over MCP stdio. Open the retrieval database read-only. Keep stdout reserved for protocol messages.
- Fail closed on unsupported or ambiguous version resolution and invalid evidence provenance. Verify exact snapshot membership and reconstruct quotes from original bytes. Content hashes help with integrity. Delimiters and injection filters cannot establish trust in source instructions or semantic claims.

Report vulnerabilities privately to the maintainers using GitHub private vulnerability reporting if enabled. Avoid public disclosure of exploit details before coordination.
