"""Bounded lexical query construction and deterministic ranking primitives."""

import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from refbound.inputs import InputError

_WORD = re.compile(r"[^\W_]+")
_UNIT = r"[A-Za-z_][A-Za-z_0-9]*"
_SYMBOL = re.compile(
    rf"(?<![\w.-])(?:--?[A-Za-z][A-Za-z0-9_-]*|{_UNIT}(?:\.{_UNIT})*)(?![\w-]|\.[\w])"
)
_CAMEL = re.compile(r"[a-z0-9][A-Z]")
_QUOTED = re.compile(r'"[^"\n]*"|[^"\n]+|"|\n')
MAX_SYMBOLS = 16


@dataclass(frozen=True)
class RetrievalSettings:
    rrf_k: int = 60
    bm25_weight: float = 1.0
    dense_weight: float = 1.0
    symbol_weight: float = 1.5
    candidate_limit: int = 30
    result_limit: int = 10
    tie_budget: int = 64
    occurrence_limit: int = 3

    def __post_init__(self) -> None:
        for name, upper in (
            ("rrf_k", 1000),
            ("candidate_limit", 100),
            ("result_limit", 30),
            ("tie_budget", 128),
            ("occurrence_limit", 5),
        ):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= upper:
                raise InputError(f"retrieval.{name} must be an integer from 1 to {upper}")
        for weight in (self.bm25_weight, self.dense_weight, self.symbol_weight):
            if type(weight) not in {int, float} or not 0 < weight <= 10:
                raise InputError(
                    "retrieval weights must be finite numbers greater than 0 and at most 10"
                )

    def weights(self) -> dict[str, float]:
        return {"bm25": self.bm25_weight, "dense": self.dense_weight, "symbol": self.symbol_weight}


@dataclass(frozen=True)
class Match:
    chunk: str
    score: float
    occurrence: int | None = None


@dataclass(frozen=True)
class Component:
    rank: int
    score: float


@dataclass(frozen=True)
class Fused:
    chunk: str
    score: float
    components: dict[str, Component]
    preferred_occurrence: int | None


def weighted_rrf(
    channels: Mapping[str, Sequence[Match]], weights: Mapping[str, float], k: int
) -> list[Fused]:
    ranked: dict[str, dict[str, Component]] = defaultdict(dict)
    occurrences: dict[str, dict[str, int]] = defaultdict(dict)
    for channel in sorted(channels):
        seen: set[str] = set()
        for item in channels[channel]:
            if item.chunk in seen:
                continue
            seen.add(item.chunk)
            ranked[item.chunk][channel] = Component(len(seen), item.score)
            if item.occurrence is not None:
                occurrences[item.chunk][channel] = item.occurrence
    result = []
    for chunk, components in ranked.items():
        preferences = occurrences[chunk]
        fused = Fused(
            chunk,
            math.fsum(weights[channel] / (k + part.rank) for channel, part in components.items()),
            components,
            preferences.get("bm25", preferences.get("symbol")),
        )
        result.append(fused)
    return sorted(result, key=lambda item: (-item.score, item.chunk))


def lexical_query(question: str, *, truncate: bool = False) -> str:
    """Only quoted tokenizer-safe terms and fixed ORs enter the FTS grammar."""
    clauses = []
    count = 0
    for part in _QUOTED.findall(question):
        terms = _WORD.findall(part)
        if truncate:
            terms = [term[:128] for term in terms[: 32 - count]]
        count += len(terms)
        if count > 32 or any(len(term) > 128 for term in terms):
            raise InputError(
                "question exceeds the lexical limit of 32 words or 128 characters per word"
            )
        if part.startswith('"') and part.endswith('"') and len(part) > 1 and terms:
            clauses.append('"' + " ".join(terms) + '"')
        else:
            clauses.extend(f'"{term}"' for term in terms)
        if truncate and count == 32:
            break
    return " OR ".join(dict.fromkeys(clauses))


def query_symbols(question: str, hint: str | None) -> frozenset[str]:
    found = set()
    for match in _SYMBOL.finditer(question):
        symbol = match[0]
        left = question[match.start() - 1] if match.start() else ""
        right = question[match.end() : match.end() + 1]
        if (
            symbol.startswith("-")
            or "_" in symbol
            or "." in symbol
            or _CAMEL.search(symbol)
            or (len(symbol) > 1 and symbol.isupper())
            or (left == right == "`")
            or right == "("
        ):
            if len(symbol) > 128:
                raise InputError("technical identifiers must be at most 128 characters")
            found.add(symbol)
    if hint is not None:
        if len(hint) > 128 or not _SYMBOL.fullmatch(hint):
            raise InputError("provide one exact identifier as --symbol")
        found.add(hint)
    if len(found) > MAX_SYMBOLS:
        raise InputError(f"question exceeds the {MAX_SYMBOLS}-identifier limit")
    return frozenset(found)


def symbol_score(text: str, identifiers: frozenset[str]) -> int:
    found: dict[str, int] = {}
    for match in _SYMBOL.finditer(text):
        token = match[0]
        if token in identifiers:
            found[token] = 2
        if "." in token:
            leaf = token.rsplit(".", 1)[1]
            if leaf in identifiers:
                found.setdefault(leaf, 1)
    return sum(found.values())
