"""Tests for the dedicated security pass."""

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.security_pass import (
    SECURITY_REVIEW_SYSTEM_PROMPT,
    SECURITY_CATEGORIES,
    mark_security,
    merge_findings,
)


def make_issue(**overrides):
    base = dict(file="src/x.py", line=1, severity=Severity.MEDIUM, message="m", confidence=0.9)
    base.update(overrides)
    return ReviewIssue(**base)


def test_security_prompt_lists_classes_and_excludes():
    assert "injection" in SECURITY_REVIEW_SYSTEM_PROMPT.lower()
    assert "UNTRUSTED" in SECURITY_REVIEW_SYSTEM_PROMPT.upper()
    assert len(SECURITY_CATEGORIES) >= 10
    assert "EXCLUDE" in SECURITY_REVIEW_SYSTEM_PROMPT


def test_mark_security_forces_category_and_clamps():
    out = mark_security([make_issue(category=IssueCategory.BUG, confidence=1.7)])
    assert out[0].category == IssueCategory.SECURITY
    assert out[0].confidence == 1.0


def test_merge_findings_dedupes_and_sorts():
    general = [make_issue(category=IssueCategory.BUG, message="g", severity=Severity.LOW, confidence=0.9)]
    security = [make_issue(category=IssueCategory.BUG, message="s", severity=Severity.HIGH, confidence=0.9)]
    out = merge_findings(general, security)
    # security set forced to SECURITY category; different category from general -> both kept
    assert any(i.category == IssueCategory.SECURITY for i in out)
    assert out[0].severity == Severity.HIGH  # sorted severity first


def test_merge_findings_floor():
    out = merge_findings([], [make_issue(confidence=0.3)], confidence_floor=0.5)
    assert out == []
