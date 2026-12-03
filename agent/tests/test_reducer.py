"""Tests for the reworked reducer (matches agent.schemas.review_output.ReviewIssue)."""

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.supervisor.reducer import Reducer, reduce_issues


def make_issue(**overrides):
    base = dict(
        file="src/app.py",
        line=10,
        severity=Severity.MEDIUM,
        message="something is wrong",
        suggestion=None,
        category=IssueCategory.BUG,
        confidence=0.6,
    )
    base.update(overrides)
    return ReviewIssue(**base)


def test_empty_returns_empty():
    assert Reducer().reduce([], []) == []
    assert reduce_issues([], []) == []


def test_dedup_merges_same_location_and_category():
    a = make_issue(message="A", confidence=0.5, severity=Severity.MEDIUM)
    b = make_issue(message="B", confidence=0.7, severity=Severity.HIGH, line=11)
    out = Reducer(line_proximity_threshold=3).reduce([a], [b])
    assert len(out) == 1
    merged = out[0]
    # highest severity wins, confidence boosted, distinct messages combined
    assert merged.severity == Severity.HIGH
    assert merged.confidence > 0.7
    assert "Additional context" in merged.message


def test_different_categories_not_merged():
    a = make_issue(category=IssueCategory.BUG, message="bug")
    b = make_issue(category=IssueCategory.SECURITY, message="sec")
    out = Reducer().reduce([a, b], [])
    assert len(out) == 2


def test_sorted_severity_then_confidence():
    low = make_issue(severity=Severity.LOW, line=1, message="low")
    crit = make_issue(severity=Severity.CRITICAL, line=99, message="crit", file="src/z.py")
    out = Reducer().reduce([low, crit], [])
    assert out[0].severity == Severity.CRITICAL


def test_honest_global_cap_keeps_most_severe():
    issues = [
        make_issue(severity=Severity.LOW, line=i, message=f"m{i}", file=f"f{i}.py", confidence=0.5)
        for i in range(10)
    ]
    issues.append(make_issue(severity=Severity.CRITICAL, line=1, message="crit", file="x.py"))
    out = Reducer(max_total_issues=3, max_issues_per_file=20).reduce(issues, [])
    assert len(out) == 3
    assert out[0].severity == Severity.CRITICAL


def test_per_file_cap():
    issues = [make_issue(line=i, message=f"m{i}", confidence=0.5) for i in range(10)]
    out = Reducer(max_issues_per_file=2, max_total_issues=100).reduce(issues, [])
    assert len(out) <= 2


def test_does_not_crash_on_missing_line():
    issue = make_issue(line=0)
    out = Reducer().reduce([issue], [])
    assert out and out[0].file == "src/app.py"
