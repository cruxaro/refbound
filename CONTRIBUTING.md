# Contributing

Development takes place in the private Refbound repository. Use Python 3.12.16 and uv 0.13.13. Sync the lock before changing code, and keep test and probe runs offline once dependencies are available.

```sh
uv sync --locked --python 3.12.16
uv lock --check
uv sync --locked --offline
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
git diff --check
```

Use original synthetic fixtures for regression tests. Keep models, downloaded repositories, generated indexes, personal paths, credentials, and reviewer records outside tracked files. Index explicitly authorized immutable Git objects and preserve source attribution. Consult the [security requirements](SECURITY.md) for private disclosure.

Preserve the existing evaluation split and original labels. Keep independent review decisions and corrections in a separate record tied to the frozen case digests. The [evaluation protocol](docs/evaluation.md) sets the conditions for using the held-out split.

Original contributions use the repository's [Apache-2.0 license](LICENSE). Identify separately licensed inputs and record their attribution in [third-party notices](THIRD_PARTY_NOTICES.md).
