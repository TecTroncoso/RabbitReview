"""Phase 2.1 structured output + repair."""

from agent.subagents.review_agent import CodeReviewAgent


def _agent():
    return CodeReviewAgent()


def test_parse_bare_array():
    a = _agent()
    issues = a._parse_review_response('[{"file":"x.py","line":1,"severity":"high","message":"m"}]', "x.py")
    assert len(issues) == 1 and issues[0].severity.value == "high"
    assert a._last_parse_ok


def test_parse_issues_wrapper():
    a = _agent()
    raw = '{"issues":[{"file":"x.py","line":1,"severity":"low","message":"m"}]}'
    issues = a._parse_review_response(raw, "x.py")
    assert len(issues) == 1 and issues[0].message == "m"
    assert a._last_parse_ok


def test_malformed_sets_last_parse_ok_false():
    a = _agent()
    issues = a._parse_review_response("this is not json at all", "x.py")
    assert issues == [] and a._last_parse_ok is False


def test_no_issues_array_is_ok():
    a = _agent()
    assert a._parse_review_response("[]", "x.py") == [] and a._last_parse_ok
