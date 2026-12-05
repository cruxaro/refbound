# Refbound

Evidence, bound to version.

Refbound is a local-first, version-aware documentation evidence engine with hybrid retrieval, API change detection and verifiable citations. M0 establishes the specification and feasibility baseline. Retrieval, ingestion, API analysis and MCP contracts are specified for later implementation.

## Development

Use Python 3.12 and uv. From the project root:

```sh
uv sync --locked --python 3.12
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
```

The default tests use synthetic fixtures and run offline after dependencies are installed. See [M0 verification](docs/m0-verification.md) for model provisioning and probe results.

- [Specification and evaluation protocol](SPEC.md)
- [Security requirements](SECURITY.md)
- [Brand guidelines](docs/brand.md)
- [Apache-2.0 license](LICENSE)
