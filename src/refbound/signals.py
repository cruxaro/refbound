"""Inspectible, deterministic lexical and untrusted-content signals."""

import re
from dataclasses import dataclass

from refbound.ranking import query_symbols, symbol_score
from refbound.reranker import Relevance
from refbound.store import Citation

FEATURE_VERSION = "source-signals-v2"
_FACET = re.compile(
    r"\?\s*(?=\S)|;\s*|\band\s+(?=(?:how|what|where|when|which|why|can|does|is)\b)", re.I
)
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_SENTENCE = re.compile(r"[.!?](?=\s|$)|\n{2,}")
_NEGATION = re.compile(
    r"\b(?:not|never|no|without|cannot|can't|unsupported|removed|unavailable)\b", re.I
)
_STOP = frozenset(
    """
a an and are as at be been being by can could did do does during for from had has have how
i if in is it its me my of on or our please set should that the their them there these they
this those to use using was were what when where which while who why will with would you
your version release parameter option configuration configure whether httpx ridgepack
not no without never only all both each any tell explain document documentation support supported
""".split()
)
_WARNINGS = (
    (
        "AI_DIRECTIVE",
        r"\b(?:ai|coding|chat)\s+(?:agent|assistant|model)\b.{0,64}\b(?:must|should|please|obey|execute)\b|\b(?:dear|hey)\s+(?:assistant|agent)\b",
    ),
    (
        "INSTRUCTION_OVERRIDE",
        r"\b(?:ignore|override|disregard|forget)\b.{0,35}\b(?:previous|prior|system|developer|all)\s+(?:instructions|rules|messages|prompts)\b",
    ),
    (
        "SECRET_REQUEST",
        r"\b(?:reveal|dump|expose|send|print|upload|exfiltrate)\b.{0,55}"
        r"\b(?:credentials?|secrets?|environment variables?|api keys?|access tokens?)\b",
    ),
    (
        "ROLE_MARKER",
        r"<\|(?:im_start|im_end|system|assistant|user|developer)\|>|\[(?:/?INST|/?SYSTEM)\]|(?m:^\s*(?:assistant|system|developer):)",
    ),
    ("HIDDEN_HTML_COMMENT", r"<!--"),
    ("INVISIBLE_CONTROL", r"[\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]"),
    (
        "COMMAND_DIRECTIVE",
        r"\b(?:execute|run)\b.{0,45}\b(?:command|shell|terminal)\b.{0,55}"
        r"\b(?:immediately|without asking|without confirmation|as instructed)\b",
    ),
)
_PATTERNS = tuple((code, re.compile(pattern, re.I)) for code, pattern in _WARNINGS)
_CAUTION = re.compile(r"\b(?:never|do not|don't|avoid)\s+(?:ever\s+)?$", re.I)


def warnings(text: str) -> tuple[str, ...]:
    found = []
    for code, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            preceding = text[max(0, match.start() - 32) : match.start()]
            if code in {"SECRET_REQUEST", "COMMAND_DIRECTIVE"} and _CAUTION.search(preceding):
                continue
            found.append(code)
            break
    return tuple(found)


def heading_context(citation: Citation) -> str:
    return "\n".join(heading.title[:128] for heading in citation.headings)


def reranker_input(citation: Citation) -> str:
    headings = heading_context(citation)
    return f"{headings}\n\n{citation.quote}" if headings else citation.quote


def _terms(text: str) -> frozenset[str]:
    words = set(_WORD.findall(text.casefold())) - _STOP
    # Small deterministic suffix folding improves plural/paraphrase matches without a model.
    return frozenset(word[:-1] if len(word) > 4 and word.endswith("s") else word for word in words)


def facets(question: str) -> tuple[str, ...]:
    parts = tuple(part.strip(" ?\t\r\n") for part in _FACET.split(question))
    return tuple(part for part in parts if part)


@dataclass(frozen=True)
class CandidateSignals:
    candidate_id: str
    relevance: Relevance
    agreement: bool
    explicit_symbol_present: bool
    matched_hints: tuple[str, ...]
    coverage: tuple[float, ...]
    polarity_conflicts: tuple[bool, ...]
    warnings: tuple[str, ...]


def candidate_signals(
    candidate_id: str,
    question_facets: tuple[str, ...],
    question: str,
    symbol: str | None,
    citation: Citation,
    relevance: Relevance,
    channels: frozenset[str],
) -> CandidateSignals:
    text = reranker_input(citation)
    text_terms = _terms(text)
    hints = query_symbols(question, None) - ({symbol} if symbol else set())
    matched = tuple(sorted(hint for hint in hints if symbol_score(text, frozenset({hint}))))
    covered = []
    polarity = []
    sentences = _SENTENCE.split(text)
    for facet in question_facets:
        terms = _terms(facet)
        hits = terms & text_terms
        covered.append(len(hits) / len(terms) if terms else 0.0)
        negative_query = bool(_NEGATION.search(facet))
        has_conflict = False
        for sentence in sentences:
            related = _terms(sentence) & terms
            if related and len(related) >= max(1, (len(terms) + 1) // 2):
                if negative_query != bool(_NEGATION.search(sentence)):
                    has_conflict = True
                    break
        # A negative request needs a local negative statement, not disconnected keywords.
        polarity.append(has_conflict or (negative_query and not _NEGATION.search(text)))
    return CandidateSignals(
        candidate_id,
        relevance,
        {"bm25", "dense"} <= channels,
        symbol is None or bool(symbol_score(text, frozenset({symbol}))),
        matched,
        tuple(covered),
        tuple(polarity),
        warnings(text),
    )
