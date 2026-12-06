"""Immutable records for the Python surface observed by the static analyzer."""

import json
import keyword
import re
from dataclasses import dataclass
from hashlib import sha256

from refbound.inputs import InputError

GRIFFE_VERSION = "2.4.1"
ANALYZER = sha256(
    b"griffe=2.4.1;api-shape=1;python-3.12;local-static;ast-guards=1;"
    b"all-and-path-visibility;physical-source-lines-with-decorators;declared-signatures"
).hexdigest()


def import_name(value: str) -> str:
    if len(value) > 512 or not all(
        re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", part) and not keyword.iskeyword(part)
        for part in value.split(".")
    ):
        raise InputError("provide a dotted Python import or symbol name")
    return value


def stable_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, order=True)
class Issue:
    scope: str
    code: str


@dataclass(frozen=True)
class Parameter:
    name: str
    kind: str
    required: bool
    default: str | None
    annotation: str | None


@dataclass(frozen=True)
class Location:
    role: str
    path: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str
    visibility: str
    alias_target: str | None = None
    parameters: tuple[Parameter, ...] | None = None
    returns: str | None = None
    annotation: str | None = None
    value: str | None = None
    calling: str | None = None
    concerns: tuple[str, ...] = ()
    locations: tuple[Location, ...] = ()


def decode_symbol(raw: dict[str, object]) -> Symbol:
    # JSON is produced by the isolated extractor and stored in the local index.
    parameters = raw.pop("parameters", None)
    locations = raw.pop("locations", [])
    concerns = raw.pop("concerns", [])
    if (
        not isinstance(locations, list)
        or not isinstance(concerns, list)
        or (parameters is not None and not isinstance(parameters, list))
    ):
        raise ValueError("invalid stored API shape")
    symbol = Symbol(
        **raw,  # type: ignore[arg-type]
        parameters=None if parameters is None else tuple(Parameter(**item) for item in parameters),
        locations=tuple(Location(**item) for item in locations),
        concerns=tuple(concerns),
    )
    import_name(symbol.name)
    if len(symbol.locations) > 4 or (
        symbol.parameters is not None and len(symbol.parameters) > 256
    ):
        raise ValueError("API shape exceeds analysis bounds")
    return symbol


@dataclass(frozen=True)
class Analysis:
    issues: tuple[Issue, ...]
    symbols: tuple[Symbol, ...]
