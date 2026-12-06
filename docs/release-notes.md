# Refbound 0.1.0 private candidate

Refbound retrieves verified documentation evidence for exact Python distribution versions and compares public Python API shapes across immutable snapshots. The CLI includes an offline readiness check. Four read-only MCP tools share the same store and verification paths.

The approved external corpus for this candidate is HTTPX 0.27.2 and 0.28.1. Synthetic tests cover version scoping, citation failures, incomplete APIs, and local subprocess behavior. The policy remains development-only pending independently reviewed final evaluation.

Tested environments are Python 3.12.16 on macOS arm64 and Linux x86-64, with availability recorded in the candidate report. Both SQLite schema 1 and schema 2 remain supported. The builds contain no model assets or external corpora. Provision models explicitly from their pinned sources before local hybrid queries.

The candidate is for private use and verification. See the [public-release readiness checklist](release-readiness.md) and the [changelog](../CHANGELOG.md).
