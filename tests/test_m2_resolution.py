"""Exact pins and a fail-closed subset of universal uv locks."""

from pathlib import Path

import pytest

from refbound.resolution import resolve_version

_HEADER = """
version = 1
revision = 5
requires-python = ">=3.12,<3.13"

[[package]]
name = "project"
version = "0.1"
source = { virtual = "." }
"""


def write_lock(path: Path, dependencies: str, entries: str, extra: str = "") -> Path:
    path.write_text(_HEADER + "\n" + dependencies + "\n" + extra + "\n" + entries)
    return path


def entry(version: str, *, registry: str = "https://pypi.org/simple", markers: str = "") -> str:
    return f'''
[[package]]
name = "demo-pkg"
version = "{version}"
source = {{ registry = "{registry}" }}
{markers}
'''


@pytest.mark.parametrize(
    ("supplied", "normalized"),
    [
        ("v1.0RC1", "1.0rc1"),
        ("==1.0rc1+check", "1.0rc1+check"),
        ("1.0.post1", "1.0.post1"),
        ("1.0+Local_1", "1.0+local.1"),
    ],
)
def test_exact_pin_precedes_even_unreadable_lock(
    tmp_path: Path, supplied: str, normalized: str
) -> None:
    result = resolve_version("Demo_Pkg", supplied, tmp_path / "missing.lock")
    assert result.target is not None
    assert (result.target.package, result.target.version) == ("demo-pkg", normalized)


@pytest.mark.parametrize(
    ("pin", "code"),
    [
        (">=1,<2", "VERSION_RANGE"),
        ("==1.*", "VERSION_RANGE"),
        ("not-a-version", "INVALID_VERSION"),
        (None, "VERSION_REQUIRED"),
    ],
)
def test_missing_and_malformed_pin(pin: str | None, code: str) -> None:
    result = resolve_version("demo-pkg", pin, None)
    assert result.target is None and result.diagnostic is not None
    assert result.diagnostic.code == code


def test_lock_selects_host_marker_and_only_reachable_distributions(tmp_path: Path) -> None:
    lock = write_lock(
        tmp_path / "uv.lock",
        'dependencies = [{ name = "Demo.Pkg" }]',
        entry("1.0rc2", markers="resolution-markers = [\"python_version == '3.12'\"]")
        + entry("1.1", markers="resolution-markers = [\"python_version == '3.11'\"]"),
    )
    outcome = resolve_version("Demo_Pkg", None, lock)
    assert outcome.target is not None and outcome.target.version == "1.0rc2"
    assert resolve_version("unrelated", None, lock).verdict == "VERSION_UNAVAILABLE"
    committed = Path(__file__).resolve().parents[1] / "uv.lock"
    transitive = resolve_version("tokenizers", None, committed)
    assert transitive.target is not None and transitive.target.version == "0.23.3"
    assert resolve_version("pytest", None, committed).verdict == "VERSION_AMBIGUOUS"


@pytest.mark.parametrize("kind", ["source", "versions", "unknown-marker", "group", "group-only"])
def test_ambiguous_lock_never_selects_an_indexed_version(tmp_path: Path, kind: str) -> None:
    dependencies = 'dependencies = [{ name = "demo-pkg" }]'
    extra = ""
    entries = entry("1.0")
    if kind == "source":
        entries += entry("1.0", registry="https://other.example.invalid/simple")
    elif kind == "versions":
        entries += entry("2.0")
    elif kind == "unknown-marker":
        dependencies = """dependencies = [{ name = "demo-pkg", marker = "extra == 'test'" }]"""
    elif kind in {"group", "group-only"}:
        dependencies = (
            'dependencies = [{ name = "demo-pkg", version = "1.0" }]' if kind == "group" else ""
        )
        extra = '[package.dev-dependencies]\nqa = [{ name = "demo-pkg", version = "2.0" }]'
        entries += entry("2.0")
    lock = write_lock(tmp_path / "uv.lock", dependencies, entries, extra)
    result = resolve_version("Demo-Pkg", None, lock)
    assert result.target is None and result.verdict == "VERSION_AMBIGUOUS"
    assert result.diagnostic is not None and result.diagnostic.code.startswith("LOCKFILE_")


@pytest.mark.parametrize(
    "content", ["version = 99", '[manifest]\nmembers = ["project"]', "invalid="]
)
def test_unknown_uv_structure_is_unavailable(tmp_path: Path, content: str) -> None:
    path = tmp_path / "uv.lock"
    path.write_text(content)
    result = resolve_version("demo-pkg", None, path)
    assert result.target is None and result.verdict == "VERSION_UNAVAILABLE"
    assert result.diagnostic is not None and result.diagnostic.code == "LOCKFILE_UNSUPPORTED"
