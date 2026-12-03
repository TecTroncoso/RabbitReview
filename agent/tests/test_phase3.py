"""Tests for Phase 3 publishing."""

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.reviewstate import (
    REVIEW_MARKER, fingerprint, render_state, extract_state, extract_sha,
    marker_line, diff_findings, should_skip_idempotent, ReviewState, FindingState, render_resolved_section,
)
from agent.suggestion import normalize_suggestion, is_committable, apply_suggestion_policy, render_github_suggestion
from agent.commands import parse_command, is_authorized, is_bot_loop, Command
from agent.publishing import compute_outputs, maybe_fail, render_summary, ADVISORY_EVENT, t


def make_issue(**overrides):
    base = dict(file="src/app.py", line=10, severity=Severity.HIGH, message="X", category=IssueCategory.BUG, confidence=0.95)
    base.update(overrides)
    return ReviewIssue(**base)


# ---- reviewstate ----
def test_fingerprint_line_shift_tolerant():
    a = make_issue(line=10); b = make_issue(line=42)
    assert fingerprint(a) == fingerprint(b)  # same file+cat+msg
    assert fingerprint(a) != fingerprint(make_issue(message="other"))


def test_state_roundtrip_and_anti_spoofing():
    st = ReviewState(sha="abc123", findings=[FindingState(fingerprint="f", file="x", line=1, severity="high", message="m")])
    body = marker_line("abc123") + "\nsummary\n" + render_state(st)
    got = extract_state(body)
    assert got and got.sha == "abc123" and got.findings[0].fingerprint == "f"
    assert extract_sha(body) == "abc123"
    # SHA only from first line; spoofed later line ignored
    spoof = "hello\n" + marker_line("deadbeef")
    assert extract_sha(spoof) is None
    assert REVIEW_MARKER in body


def test_unparseable_state_fails_open():
    assert extract_state(REVIEW_MARKER + " x\n<!-- openrabbit-state: !!!notbase64!!! -->").findings == []


def test_diff_findings_fresh_unchanged_outdated_resolved():
    prev = ReviewState(sha="old", findings=[
        FindingState(fingerprint=fingerprint(make_issue(message="keep", line=5)), file="src/app.py", line=5, severity="high", message="keep"),
        FindingState(fingerprint=fingerprint(make_issue(message="move", line=5)), file="src/app.py", line=5, severity="high", message="move"),
        FindingState(fingerprint=fingerprint(make_issue(message="gone", line=5)), file="src/app.py", line=5, severity="high", message="gone"),
    ])
    current = [
        make_issue(message="keep", line=5),     # unchanged
        make_issue(message="move", line=50),    # outdated (line moved, fp match)
        make_issue(message="brand new", line=7),# fresh
    ]
    d = diff_findings(prev, current, line_shift_tolerance=3)
    assert len(d.unchanged) == 1 and len(d.outdated) == 1 and len(d.fresh) == 1
    assert len(d.resolved) == 1 and d.resolved[0].message == "gone"
    assert render_resolved_section(d.resolved).startswith("### ✅")


def test_idempotent_skip():
    body = marker_line("HEADSHA")
    assert should_skip_idempotent(body, "HEADSHA")
    assert not should_skip_idempotent(body, "OTHER")
    assert not should_skip_idempotent("", "HEADSHA")


# ---- suggestion ----
def test_normalize_suggestion_single_line_only():
    assert normalize_suggestion("  x=1  ") == "x=1"
    assert normalize_suggestion("x=1\ny=2") is None
    assert normalize_suggestion("   ") is None
    assert normalize_suggestion(None) is None

def test_committable_gate():
    ok = make_issue(suggested_code="x=1", confidence=0.95)
    low = make_issue(suggested_code="x=1", confidence=0.5)
    multi = make_issue(suggested_code="x=1\ny=2", confidence=0.99)
    assert is_committable(ok) and not is_committable(low) and not is_committable(multi)
    assert apply_suggestion_policy(low).suggested_code is None
    assert render_github_suggestion("x=1").startswith("```suggestion")


# ---- commands ----
def test_parse_commands():
    assert parse_command("@openrabbit review").command == Command.REVIEW
    assert parse_command("@openrabbit resolve").command == Command.RESOLVE
    assert parse_command("@openrabbit ignore").command == Command.IGNORE
    assert parse_command("go with A").command == Command.GO_WITH and parse_command("go with b").arg == "B"
    assert parse_command("nothing here") is None

def test_allowlist_fail_closed():
    assert not is_authorized("alice", [], require_allowlist=True)
    assert is_authorized("alice", ["Alice"])
    assert not is_authorized("mallory", ["alice"])

def test_bot_loop_prevention():
    assert is_bot_loop(author_login="openrabbit", bot_login="openrabbit", comment_body="x")
    assert is_bot_loop(author_login="x", bot_login="openrabbit", comment_body=REVIEW_MARKER)
    assert is_bot_loop(author_login="x", bot_login="openrabbit", comment_body="x", is_bot_author=True)
    assert not is_bot_loop(author_login="alice", bot_login="openrabbit", comment_body="@openrabbit review")


# ---- publishing ----
def test_outputs_and_fail_on():
    issues = [make_issue(severity=Severity.CRITICAL), make_issue(severity=Severity.LOW, line=2)]
    o = compute_outputs(issues)
    assert o.findings_count == 2 and o.critical_count == 1
    assert maybe_fail(issues, "critical") and not maybe_fail(issues, "none")

def test_advisory_and_i18n_and_summary():
    assert ADVISORY_EVENT == "COMMENT"
    assert t("zh-CN", "title") != t("en", "title")
    s = render_summary([make_issue()], files_reviewed=1, language="en", human_signoff_required=True)
    assert "AI Code Review Summary" in s and "human sign-off required" in s and "not an approval" in s
    s2 = render_summary([], language="zh-CN")
    assert "LGTM" in s2
