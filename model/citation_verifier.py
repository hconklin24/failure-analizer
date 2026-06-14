from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Sequence

"""Deterministic verifier for an evidence-only analysis output.

This is the runtime counterpart to the structural instruction-set tests: those
check that the *prompt* demands cited evidence; this checks that a given *output*
actually complied. It runs no agent — it is a pure function over text, so it is
fully unit-testable, and it can be used as a guardrail to reject any answer that
violates the evidence contract.

Pure-structural core: it verifies what can be checked from the output text plus
the log it was given. Resolving ``path:line`` source citations against an actual
Azure checkout is intentionally out of scope here and can layer on later.
"""

# Speculation markers the agent's own prose must not contain. Tunable: each match
# reports the term, so false positives are visible and the list can be adjusted.
# "should" is deliberately excluded — it is too common in legitimate evidence
# phrasing to ban without heavy false positives.
DEFAULT_HEDGING_TERMS: tuple[str, ...] = (
    "likely",
    "unlikely",
    "probably",
    "presumably",
    "perhaps",
    "maybe",
    "i suspect",
    "i think",
    "i believe",
    "i assume",
    "appears to",
    "seems",
    "speculate",
    "speculation",
    "my guess",
)

# The two permitted conclusion verdicts.
VERDICTS: tuple[str, ...] = ("EVIDENCE-BACKED CAUSE", "INSUFFICIENT EVIDENCE")

# Markers that introduce a quoted line lifted from the run logs.
_CITATION_MARKERS = ("log/trace", "logcat", "console", "trace", "log")
# A citation never spans a line break (`[^"\n]`): this keeps a marker word that
# happens to appear *inside* an unrelated quote — e.g. `("attachment #1: trace")`
# — from opening a span that swallows the rest of the document up to the next
# quote several paragraphs away.
_CITATION_RE = re.compile(
    r"\b(?:" + "|".join(_CITATION_MARKERS) + r")\s*[:\-—]?\s*\"([^\"\n]+)\"",
    re.IGNORECASE,
)
_QUOTED_SPAN_RE = re.compile(r"\"[^\"]*\"")
# Decoration the agent may add around a cited line that the raw log never has:
# markdown backticks and backslash escapes (a model citing a log line that
# itself contains quotes often emits `\"`). Stripped from both sides before
# comparison, so it only removes formatting, never content.
_DECORATION_RE = re.compile(r"[`\\]+")


@dataclass(frozen=True)
class Violation:
    """A single breach of the evidence contract."""

    kind: str  # "hedging" | "conclusion" | "citation"
    message: str

    def __str__(self) -> str:
        return f"[{self.kind}] {self.message}"


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _strip_markup(text: str) -> str:
    """Strip backticks and backslash escapes so a cited line the agent decorated
    (wrapping an element in `<button>` backticks, or escaping inner quotes as
    `\\"`) still matches the raw log, which carries no such formatting. Applied
    symmetrically to the output quote and the log, so it removes decoration, not
    content."""
    return _DECORATION_RE.sub("", text)


def find_hedging(
    prose: str, terms: Sequence[str] = DEFAULT_HEDGING_TERMS
) -> List[Violation]:
    """Return one violation per distinct hedging term found in ``prose``.

    Scan only text the agent asserts in its own voice — strip quoted citations
    first (see ``verify_analysis``) so a banned word inside a cited log line is
    not mistaken for the agent speculating.
    """
    violations: List[Violation] = []
    seen: set[str] = set()
    for term in terms:
        key = term.lower()
        if key in seen:
            continue
        if re.search(r"\b" + re.escape(term) + r"\b", prose, re.IGNORECASE):
            seen.add(key)
            violations.append(
                Violation("hedging", f'banned hedging/speculation term: "{term}"')
            )
    return violations


def _conclusion_section(output: str) -> str | None:
    heading = re.search(r"(?im)^[ \t]*##[ \t]+Conclusion[ \t]*$", output)
    if heading is None:
        return None
    start = heading.end()
    nxt = re.search(r"(?im)^[ \t]*##[ \t]+\S", output[start:])
    end = start + nxt.start() if nxt else len(output)
    return output[start:end]


def check_conclusion(output: str) -> List[Violation]:
    """Verify the output has a Conclusion stating exactly one licensed verdict."""
    section = _conclusion_section(output)
    if section is None:
        return [Violation("conclusion", "missing '## Conclusion' section")]

    present = [verdict for verdict in VERDICTS if verdict in section]
    if not present:
        return [
            Violation(
                "conclusion",
                "conclusion states neither EVIDENCE-BACKED CAUSE nor "
                "INSUFFICIENT EVIDENCE",
            )
        ]
    if len(present) > 1:
        return [
            Violation(
                "conclusion",
                "conclusion states both verdicts; exactly one is allowed",
            )
        ]
    return []


def find_verdict(output: str) -> str | None:
    """Return the single conclusion verdict present, or None if absent/ambiguous."""
    section = _conclusion_section(output)
    if section is None:
        return None
    present = [verdict for verdict in VERDICTS if verdict in section]
    return present[0] if len(present) == 1 else None


def check_citations(output: str, log_text: str) -> List[Violation]:
    """Verify every quoted log citation resolves to the provided log text.

    Matching is tolerant of formatting the agent adds around evidence: quotes
    are whitespace-normalized and markdown backticks are stripped from both
    sides, so a cited line the agent wrapped in ``code`` decoration still
    resolves. Citations never cross a line break (see ``_CITATION_RE``).
    Template placeholders like ``"<quoted line>"`` are ignored, and a line that
    cannot be found is reported once even if cited in several sections.
    """
    clean_log = _normalize_ws(_strip_markup(log_text))
    violations: List[Violation] = []
    flagged: set[str] = set()
    for quote in _CITATION_RE.findall(output):
        needle = _normalize_ws(_strip_markup(quote))
        if not needle or (needle.startswith("<") and needle.endswith(">")):
            continue
        if needle in clean_log or needle in flagged:
            continue
        flagged.add(needle)
        violations.append(
            Violation(
                "citation",
                f'log citation not found in the provided log: "{quote}"',
            )
        )
    return violations


def verify_analysis(
    output: str,
    log_text: str = "",
    *,
    hedging_terms: Sequence[str] = DEFAULT_HEDGING_TERMS,
) -> List[Violation]:
    """Return every evidence-contract violation in ``output`` (empty == clean)."""
    prose = _QUOTED_SPAN_RE.sub(" ", output)  # exempt cited evidence from hedging
    return (
        find_hedging(prose, hedging_terms)
        + check_conclusion(output)
        + check_citations(output, log_text)
    )


def is_evidence_compliant(
    output: str,
    log_text: str = "",
    *,
    hedging_terms: Sequence[str] = DEFAULT_HEDGING_TERMS,
) -> bool:
    """True when ``output`` has no evidence-contract violations."""
    return not verify_analysis(output, log_text, hedging_terms=hedging_terms)
