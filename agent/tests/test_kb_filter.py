"""Tests for the reworked KBFilter (matches real ReviewIssue + KBClient)."""

import pytest

from agent.schemas.common import KBContext
from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.supervisor.kb_filter import KBFilter, FilterResult


def make_issue(**overrides):
    base = dict(
        file="src/db.py",
        line=42,
        severity=Severity.MEDIUM,
        message="sql injection risk here",
        category=IssueCategory.SECURITY,
        confidence=0.9,
    )
    base.update(overrides)
    return ReviewIssue(**base)


class FakeKBClient:
    """Duck-typed stand-in for KBClient."""

    def __init__(self, learnings):
        self._learnings = learnings

    async def query_context(self, file_paths=None, code_snippets=None, pr_context=None, max_learnings=5, repo=None):
        return KBContext(learnings=list(self._learnings))


@pytest.mark.asyncio
async def test_empty_issues_returns_empty():
    res = await KBFilter(kb_client=FakeKBClient([])).filter([], "o", "r")
    assert isinstance(res, FilterResult)
    assert res.kept == [] and res.removed == [] and res.modifications == 0


@pytest.mark.asyncio
async def test_no_learnings_keeps_all():
    issue = make_issue()
    res = await KBFilter(kb_client=FakeKBClient([])).filter([issue], "o", "r")
    assert res.kept == [issue] and res.removed == []


@pytest.mark.asyncio
async def test_known_false_positive_removes():
    learnings = [{
        "content": "sql injection risk here is a false positive security issue in db.py",
        "relevance_score": 0.95,
    }]
    res = await KBFilter(kb_client=FakeKBClient(learnings)).filter([make_issue()], "o", "r")
    assert res.kept == []
    assert len(res.removed) == 1


@pytest.mark.asyncio
async def test_rejected_suggestion_removes():
    learnings = [{
        "content": "[correction] user rejected sql injection risk here db.py as not applicable",
        "relevance_score": 0.95,
    }]
    res = await KBFilter(kb_client=FakeKBClient(learnings)).filter([make_issue()], "o", "r")
    assert res.kept == []
    assert len(res.removed) == 1


@pytest.mark.asyncio
async def test_kb_failure_fails_open():
    class Boom:
        async def query_context(self, **kwargs):
            raise RuntimeError("kb down")

    res = await KBFilter(kb_client=Boom()).filter([make_issue()], "o", "r")
    assert len(res.kept) == 1 and res.removed == []
