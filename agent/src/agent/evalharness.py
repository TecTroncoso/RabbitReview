"""
Eval harness (ported from OpenReviewer `eval.ts` + ai-code-reviewer fixtures).

Score `ReviewIssue` output against a golden set: **precision / recall / SNR /
line-anchoring**. Deterministic, offline. `EVAL_STRICT=1` gates. No network.

A finding matches a golden expectation if same `file`, same `line` (within
`line_tolerance`), and category-compatible (golden `category` None => any).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from agent.schemas.review_output import ReviewIssue, IssueCategory
from agent.env import env_flag


@dataclass
class Golden:
    file: str
    line: int
    category: Optional[str] = None      # None => any category
    must_mention: Optional[str] = None  # substring required in message


@dataclass
class Fixture:
    name: str
    issues: List[ReviewIssue]            # recorded agent output
    expected: List[Golden] = field(default_factory=list)   # bugs that should be found
    clean: bool = False                  # True => no findings expected


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    anchorable: int = 0
    total_posted: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 1.0

    @property
    def snr(self) -> float:
        """Signal-to-noise ratio = signal / (signal + noise)."""
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 1.0

    @property
    def line_anchoring(self) -> float:
        return self.anchorable / self.total_posted if self.total_posted else 1.0

    def as_dict(self) -> dict:
        return {
            "tp": self.tp, "fp": self.fp, "fn": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "snr": round(self.snr, 4),
            "line_anchoring": round(self.line_anchoring, 4),
        }


def _matches(issue: ReviewIssue, g: Golden, line_tolerance: int) -> bool:
    if issue.file.replace("\\", "/") != g.file.replace("\\", "/"):
        return False
    if abs(issue.line - g.line) > line_tolerance:
        return False
    if g.category is not None:
        cat = issue.category.value if issue.category else None
        if cat != g.category:
            return False
    if g.must_mention is not None and g.must_mention.lower() not in issue.message.lower():
        return False
    return True


def score_fixture(
    fixture: Fixture,
    *,
    line_tolerance: int = 2,
    valid_lines: Optional[dict] = None,
) -> Score:
    """Score recorded output vs golden. Each golden matched at most once."""
    posted = list(fixture.issues)
    score = Score(total_posted=len(posted))
    remaining = list(fixture.expected)
    matched_posted = set()

    for idx, issue in enumerate(posted):
        if valid_lines is not None and issue.line in valid_lines.get(issue.file, []):
            score.anchorable += 1
        # find a matching golden
        for gi, g in enumerate(list(remaining)):
            if _matches(issue, g, line_tolerance):
                score.tp += 1
                remaining.remove(g)
                matched_posted.add(idx)
                break

    score.fn = len(remaining)
    score.fp = len(posted) - score.tp
    if fixture.clean:
        score.fn = 0  # no expectations; any posted counts as FP
    return score


def score_corpus(fixtures: Sequence[Fixture], **kwargs) -> Score:
    total = Score()
    for fx in fixtures:
        s = score_fixture(fx, **kwargs)
        total.tp += s.tp; total.fp += s.fp; total.fn += s.fn
        total.anchorable += s.anchorable; total.total_posted += s.total_posted
    return total


def eval_strict() -> bool:
    return env_flag(["EVAL_STRICT"], default=False)
