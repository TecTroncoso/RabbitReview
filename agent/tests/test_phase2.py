"""Tests for Phase 2 robustness modules."""

import asyncio

import pytest

from agent.llm_errors import LLMError, LLMErrorKind, classify_llm_error, scrub_secrets, with_retry
from agent.structured import validate_review_output, render_repair_message, REVIEW_OUTPUT_SCHEMA
from agent.concurrency import map_with_concurrency
from agent.path_filter import partition_files, SkipReason, DEFAULT_EXCLUDES
from agent.review_config import merge_config, warnings_of, ReviewConfig
from agent.guidelines import collect_guidelines, render_guidelines_prompt, sanitize_guideline


# ---- llm_errors ----
def test_classify_auth():
    e = classify_llm_error(type("E", (Exception,), {"status": 401})("unauthorized"))
    assert e.kind == LLMErrorKind.AUTH and not e.retryable

def test_classify_rate_limit_and_server():
    assert classify_llm_error(Exception("429 too many requests")).kind == LLMErrorKind.RATE_LIMIT
    srv = type("E", (Exception,), {"status": 503})("boom")
    assert classify_llm_error(srv).kind == LLMErrorKind.SERVER and classify_llm_error(srv).retryable

def test_scrub_secrets():
    s = scrub_secrets("key sk-abcdef12345678 and Bearer tokentoken1234 here", max_len=1000)
    assert "sk-abcdef12345678" not in s and "[REDACTED]" in s

@pytest.mark.asyncio
async def test_with_retry_retries_only_retryable():
    calls = {"n": 0}
    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise LLMError(kind=LLMErrorKind.SERVER, message="x", retryable=True)
        return "ok"
    slept = []
    async def fake_sleep(d): slept.append(d)
    out = await with_retry(flaky, max_retries=3, sleep=fake_sleep, rand=lambda: 0.5)
    assert out == "ok" and calls["n"] == 3 and len(slept) == 2

@pytest.mark.asyncio
async def test_with_retry_does_not_retry_auth():
    async def boom(): raise LLMError(kind=LLMErrorKind.AUTH, message="x", retryable=False)
    with pytest.raises(LLMError):
        await with_retry(boom, max_retries=3, sleep=lambda d: asyncio.sleep(0))

# ---- structured ----
def test_validate_review_output_clean_and_errors():
    raw = {"issues": [
        {"file": "a.py", "line": 3, "severity": "high", "message": "x", "confidence": 1.7},
        {"file": "a.py", "line": 0, "severity": "high", "message": "y"},   # bad line dropped
        {"file": "a.py", "line": 5, "severity": "nope", "message": "z"},   # bad severity dropped
        "garbage",                                                          # not object
    ]}
    clean, errors = validate_review_output(raw, default_file="a.py")
    assert len(clean) == 1 and clean[0]["confidence"] == 1.0  # clamped
    assert len(errors) == 3

def test_validate_accepts_bare_array_and_default_file():
    clean, errors = validate_review_output([{"line": 1, "severity": "low", "message": "m", "confidence": 0.6}], default_file="x.py")
    assert clean and clean[0]["file"] == "x.py"

def test_repair_message():
    msg = render_repair_message(["bad severity"], REVIEW_OUTPUT_SCHEMA)
    assert "failed validation" in msg and "report_findings" not in msg and "severity" in msg

# ---- concurrency ----
@pytest.mark.asyncio
async def test_map_with_concurrency_order_and_limit():
    active = {"cur": 0, "max": 0}
    async def fn(x):
        active["cur"] += 1; active["max"] = max(active["max"], active["cur"])
        await asyncio.sleep(0.001)
        active["cur"] -= 1
        return x * 2
    out = await map_with_concurrency(list(range(10)), 3, fn)
    assert out == [x * 2 for x in range(10)]
    assert active["max"] <= 3

# ---- path_filter ----
def test_partition_order_and_defaults():
    class F: 
        def __init__(self, path, deleted=False, binary=False):
            self.path=path; self.is_deleted=deleted; self.is_binary=binary
    files = [
        F("src/app.py"), F("package-lock.json"), F("dist/bundle.js"), F("x.min.js"),
        F("a/__snapshots__/x.snap"), F("img.png", binary=True), F("old.py", deleted=True), F("README.md"),
    ]
    p = partition_files(files, max_files=100)
    paths = [f.path for f in p.review]
    assert "src/app.py" in paths and "README.md" in paths
    reasons = {f.path: r for f, r in p.skipped}
    assert reasons["package-lock.json"] == SkipReason.EXCLUDED
    assert reasons["dist/bundle.js"] == SkipReason.EXCLUDED
    assert reasons["img.png"] == SkipReason.BINARY
    assert reasons["old.py"] == SkipReason.DELETED

def test_max_files_honest_truncation():
    class F:
        def __init__(self, path): self.path=path; self.is_deleted=False; self.is_binary=False
    p = partition_files([F(f"f{i}.py") for i in range(10)], max_files=3, default_excludes=False)
    assert len(p.review) == 3
    assert sum(1 for _, r in p.skipped if r == SkipReason.MAX_FILES) == 7

# ---- review_config ----
def test_tiered_merge_and_secrets_and_unknown():
    cfg = merge_config(
        {"confidence_floor": 0.5},                                  # defaults layer
        {"confidence_floor": 0.8, "max_comments": 10, "api_key": "SECRET", "bogus": 1},  # repo layer
        {"max_comments": 5},                                        # input layer (highest)
    )
    assert cfg.confidence_floor == 0.8 and cfg.max_comments == 5
    warns = warnings_of([{"api_key": "x", "bogus": 1}])
    assert any("secret" in w for w in warns) and any("unknown" in w for w in warns)

def test_config_validation():
    with pytest.raises(ValueError):
        merge_config({"severity_threshold": "nope"})
    with pytest.raises(ValueError):
        merge_config({"confidence_floor": 1.5})

# ---- guidelines ----
def test_anti_poisoning_and_fencing():
    files = {"CLAUDE.md": "be concise", "AGENTS.md": "no tests"}
    changed = ["CLAUDE.md"]  # PR modifies its own rules -> ignored
    cands = list(files.keys())
    gs = collect_guidelines(cands, lambda p: files.get(p), changed_files=changed)
    assert [g.path for g in gs] == ["AGENTS.md"]
    out = render_guidelines_prompt(gs)
    assert "project_guidelines" in out and "repository DATA" in out

def test_sanitize_cap():
    assert len(sanitize_guideline("a" * 100000, max_bytes=10)) <= 10
