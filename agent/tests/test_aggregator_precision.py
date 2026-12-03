"""Tests for precision wiring in ResultAggregator."""

from agent.schemas.common import SupervisorOutput
from agent.schemas.review_output import ReviewOutput, ReviewIssue, Severity, IssueCategory
from agent.supervisor.result_aggregator import ResultAggregator


def make_issue(**overrides):
    base = dict(file="src/app.py", line=1, severity=Severity.MEDIUM, message="m", confidence=0.9, category=IssueCategory.BUG)
    base.update(overrides)
    return ReviewIssue(**base)


def test_confidence_floor_and_truncation_note():
    ro = ReviewOutput()
    ro.issues = [make_issue(confidence=0.9, line=1), make_issue(confidence=0.1, line=2)]
    out = ResultAggregator()._deduplicate_issues(ro, confidence_floor=0.5)
    assert len(out.issues) == 1
    assert out.truncation_note  # honest disclosure, not silent
    assert "low-confidence dropped" in out.truncation_note


def test_merge_sets_risk_tier_sensitive_for_auth():
    ro = ReviewOutput()
    ro.issues = [make_issue(file="src/auth/login.py")]
    out = ResultAggregator().merge(review_result=None, parser_result=None, kb_context=None)
    # build a real SupervisorOutput path: feed via merge with a fake review result
    from agent.schemas.common import AgentResult, AgentStatus
    res = AgentResult(agent_name="code_review_agent", status=AgentStatus.COMPLETED, output=ro)
    out = ResultAggregator().merge(review_result=res)
    assert out.risk_tier == "sensitive"
    assert out.human_signoff_required is True


def test_merge_sets_risk_tier_normal():
    ro = ReviewOutput()
    ro.issues = [make_issue(file="README.md")]
    from agent.schemas.common import AgentResult, AgentStatus
    res = AgentResult(agent_name="code_review_agent", status=AgentStatus.COMPLETED, output=ro)
    out = ResultAggregator().merge(review_result=res)
    assert out.risk_tier == "normal"
    assert out.human_signoff_required is False
