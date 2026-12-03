"""
Committable one-click suggestions (ported from ai-code-reviewer + OpenReviewer).

A GitHub ```suggestion block replaces the commented line(s). We only emit it for
single-line replacements at high confidence; everything else stays prose.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from agent.schemas.review_output import ReviewIssue

SUGGESTION_MIN_CONFIDENCE = 0.9


def normalize_suggestion(text: Optional[str]) -> Optional[str]:
    """Drop empty / whitespace-only / multi-line replacements. Single line only."""
    if text is None:
        return None
    s = text.strip("\n").strip()
    if not s:
        return None
    if "\n" in s or "\r" in s:
        return None  # multi-line suggestion -> not one-click
    return s


def render_github_suggestion(replacement: str) -> str:
    return f"```suggestion\n{replacement}\n```"


def is_committable(issue: ReviewIssue, min_confidence: float = SUGGESTION_MIN_CONFIDENCE) -> bool:
    """One-click suggestion allowed only for single-line replacement + high confidence."""
    repl = normalize_suggestion(issue.suggested_code)
    return repl is not None and issue.confidence >= min_confidence


def apply_suggestion_policy(issue: ReviewIssue, min_confidence: float = SUGGESTION_MIN_CONFIDENCE) -> ReviewIssue:
    """Keep `suggested_code` only if committable; else clear it (still show prose `suggestion`)."""
    repl = normalize_suggestion(issue.suggested_code)
    if repl is None or issue.confidence < min_confidence:
        return replace(issue, suggested_code=None)
    return replace(issue, suggested_code=repl)
