"""Tests for the grounded adversarial judge."""

import pytest

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.judge import parse_verdict, judge_one, apply_judgment, JUDGE_SYSTEM_PROMPT


def make_issue(**overrides):
    base = dict(
        file="src/app.py", line=10, severity=Severity.HIGH,
        message="null deref", category=IssueCategory.BUG, confidence=0.9,
        code_snippet="x.y",
    )
    base.update(overrides)
    return ReviewIssue(**base)


def test_parse_verdict_keep():
    v = parse_verdict('blah {"verdict":"KEEP","confidence":0.9,"receipt":"x.y","reason":"real"} trailing')
    assert v and v.keep and v.confidence == 0.9 and v.receipt == "x.y" and v.judged


def test_parse_verdict_drop():
    v = parse_verdict('{"verdict":"DROP","confidence":0.1,"reason":"not real"}')
    assert v and not v.keep


def test_parse_verdict_rejects_garbage():
    assert parse_verdict("not json") is None
    assert parse_verdict('{"verdict":"MAYBE"}') is None
    assert parse_verdict("") is None


@pytest.mark.asyncio
async def test_judge_one_drop():
    async def invoke(prompt):
        return '{"verdict":"DROP","confidence":0.9}'
    v = await judge_one(make_issue(), invoke)
    assert not v.keep


@pytest.mark.asyncio
async def test_judge_one_keep_but_below_floor_drops():
    async def invoke(prompt):
        return '{"verdict":"KEEP","confidence":0.3}'
    v = await judge_one(make_issue(), invoke, confidence_floor=0.5)
    assert not v.keep


@pytest.mark.asyncio
async def test_judge_process_failure_keeps_unverified():
    async def invoke(prompt):
        raise RuntimeError("llm down")
    v = await judge_one(make_issue(), invoke)
    assert v.keep and not v.judged


@pytest.mark.asyncio
async def test_unparseable_keeps_unverified():
    async def invoke(prompt):
        return "garbage no json"
    v = await judge_one(make_issue(), invoke)
    assert v.keep and not v.judged


@pytest.mark.asyncio
async def test_apply_judgment_filters_and_orders():
    issues = [make_issue(line=1, message="a"), make_issue(line=2, message="b", severity=Severity.LOW)]

    async def invoke(prompt):
        # drop everything mentioning 'b'
        if "b" in prompt and "message: b" in prompt:
            return '{"verdict":"DROP","confidence":0.9}'
        return '{"verdict":"KEEP","confidence":0.95}'

    out = await apply_judgment(issues, invoke, confidence_floor=0.5)
    assert len(out) == 1 and out[0].message == "a"
    assert out[0].confidence >= 0.95


def test_prompt_hardens_against_injection():
    assert "UNTRUSTED" in JUDGE_SYSTEM_PROMPT.upper()
    assert "CONCLUSION-FIRST" in JUDGE_SYSTEM_PROMPT
