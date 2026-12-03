"""Tests for Phase 4 advanced agents + learning."""

from agent.autofix import build_fix_plan, FixRequest, FixPolicy, is_bot_branch, safe_target_branch, AUTO_FIX_BRANCH_PREFIX, auto_fix_branch
from agent.triage import parse_readings, render_triage_comment, needs_force_large
from agent.tool_prepass import ToolCandidate, merge_tool_candidates, diff_scope, ci_dedupe, render_candidates_context
from agent.schemas.review_output import Severity


# ---- autofix hard lines ----
def test_autofix_draft_never_merge_never_protected():
    req = FixRequest(issue_ref="TEAM-123", decision="A", base_branch="main")
    plan = build_fix_plan(req, FixPolicy(allowlist=["alice"]), actor="alice", changed_files=["src/x.py"])
    assert plan.draft is True and plan.merge is False
    assert plan.branch.startswith(AUTO_FIX_BRANCH_PREFIX)
    assert is_bot_branch(plan.branch) and safe_target_branch(plan.branch)
    assert not safe_target_branch("main") and not safe_target_branch("master")
    assert plan.blocked_reason is None

def test_autofix_allowlist_fail_closed():
    req = FixRequest(issue_ref="X")
    assert build_fix_plan(req, FixPolicy(allowlist=["alice"]), actor="mallory").blocked_reason
    assert build_fix_plan(req, FixPolicy(allowlist=[]), actor="alice").blocked_reason  # empty allowlist => disabled

def test_branch_slug():
    assert auto_fix_branch("TEAM 123!", "b") == "auto-fix/TEAM-123-b"


# ---- triage ----
def test_parse_three_readings_ordered():
    raw = '''{"readings":[
      {"key":"C","title":"c","effort":"S"},
      {"key":"A","title":"a","effort":"M","root_cause":"rc","files":["x.py"]},
      {"key":"B","title":"b","effort":"L"}
    ]}'''
    rs = parse_readings(raw)
    assert [r.key for r in rs] == ["A", "B", "C"]
    assert needs_force_large(rs[1])  # B effort L
    assert rs[0].root_cause == "rc" and rs[0].files == ["x.py"]

def test_parse_readings_fail_closed():
    assert parse_readings("garbage") == []
    assert parse_readings('{"readings":[]}') == []

def test_render_triage_comment():
    rs = parse_readings('{"readings":[{"key":"A","title":"t","effort":"S"},{"key":"B","title":"u"},{"key":"C","title":"v"}]}')
    out = render_triage_comment(rs)
    assert "go with `go with A`" not in out  # sanity
    assert "`go with A`" in out and "three readings" in out


# ---- tool pre-pass ----
def test_tool_candidates_diff_scope_dedupe_merge():
    cands = [
        ToolCandidate(tool="gitleaks", file="a.py", line=3, message="secret", rule_id="aws", severity=Severity.HIGH),
        ToolCandidate(tool="gitleaks", file="a.py", line=3, message="secret", rule_id="aws"),  # dup
        ToolCandidate(tool="ast-grep", file="b.py", line=99, message="x"),                      # off-diff
        ToolCandidate(tool="golangci", file="a.py", line=4, message="err", rule_id="errcheck"),
    ]
    changed = {"a.py": [3, 4], "b.py": [1]}
    issues = merge_tool_candidates({"t": cands}, changed_lines=changed)
    files_lines = {(i.file, i.line) for i in issues}
    assert ("a.py", 3) in files_lines and ("a.py", 4) in files_lines
    assert ("b.py", 99) not in files_lines
    assert len(issues) == 2
    assert render_candidates_context(issues).startswith("**Deterministic tool candidates")
