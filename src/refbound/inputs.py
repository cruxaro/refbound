"""Exact package and snapshot input validation."""

import re
from dataclasses import dataclass, fields

from packaging.utils import InvalidName, canonicalize_name, canonicalize_version
from packaging.version import InvalidVersion, Version


class RefboundError(Exception):
    """An operational failure with context safe to report at the CLI boundary."""


class InputError(RefboundError):
    """An invalid user-supplied argument or configuration value."""


@dataclass(frozen=True)
class Limits:
    file_bytes: int = 512 * 1024
    snapshot_bytes: int = 16 * 1024 * 1024
    files: int = 2_000
    chunks: int = 20_000
    target_chunk_bytes: int = 4 * 1024
    chunk_bytes: int = 64 * 1024
    git_seconds: int = 10
    prepare_seconds: int = 120

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            maximum = field.default
            assert isinstance(maximum, int)
            if type(value) is not int or not 1 <= value <= maximum:
                raise InputError(f"{field.name} must be an integer from 1 to {maximum}")
        if self.target_chunk_bytes > self.chunk_bytes:
            raise InputError("target_chunk_bytes must be at most chunk_bytes")


@dataclass(frozen=True)
class PackageVersion:
    package: str
    version: str
    version_key: str


def exact_version(package: str, version: str) -> PackageVersion:
    if len(package) > 200 or len(version) > 128 or version != version.strip():
        raise InputError("provide a valid package name and an exact PEP 440 version")
    try:
        name = canonicalize_name(package, validate=True)
        parsed = Version(version)
    except (InvalidName, InvalidVersion) as error:
        raise InputError("provide a valid package name and an exact PEP 440 version") from error
    # PEP 440 equality pads the release segment with zeros, including local versions.
    return PackageVersion(name, str(parsed), canonicalize_version(parsed))


def repository_key(value: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}/[a-z0-9][a-z0-9._-]{0,79}", value, re.ASCII):
        raise InputError("repository must be a lowercase namespace/name identifier")
    return value
