"""Tests for Phase 5 reliability."""

import os

from agent.env import env_flag, env_int, env_float, env_str, kb_enabled, kb_service_url, llm_model, database_url
from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.evalharness import Fixture, Golden, score_fixture, score_corpus
from agent.checkpoint import InMemoryCheckpointStore, JsonFileCheckpointStore, Checkpoint


# ---- env ----
def test_env_aliases_and_strict(monkeypatch):
    monkeypatch.delenv("ENABLE_KB", raising=False); monkeypatch.delenv("KB_ENABLED", raising=False)
    assert kb_enabled() is False
    monkeypatch.setenv("KB_ENABLED", "true"); assert kb_enabled() is True
    monkeypatch.delenv("KB_ENABLED"); monkeypatch.setenv("ENABLE_KB", "1"); assert kb_enabled() is True
    monkeypatch.setenv("ENABLE_KB", "garbage"); assert kb_enabled(default=False) is False  # unknown -> default
    monkeypatch.setenv("KB_SERVICE_URL", "http://kb:9"); assert kb_service_url() == "http://kb:9"
    monkeypatch.setenv("LLM_MODEL", "x"); assert llm_model() == "x"

def test_env_int_float_fail_closed(monkeypatch):
    monkeypatch.setenv("X", "notanint"); assert env_int(["X"], 5) == 5
    monkeypatch.setenv("X", "3"); assert env_int(["X"], 5, minimum=4) == 4
    monkeypatch.setenv("X", "nan"); assert env_float(["X"], 1.0) == 1.0

# ---- eval ----
def _issue(file, line, msg="m", cat=None, sev=Severity.MEDIUM):
    return ReviewIssue(file=file, line=line, severity=sev, message=msg, category=cat)

def test_score_precision_recall():
    fx = Fixture(
        name="t",
        issues=[_issue("a.py", 10, "injection", IssueCategory.SECURITY), _issue("a.py", 99, "noise")],
        expected=[Golden(file="a.py", line=10, category="security")],
    )
    s = score_fixture(fx, line_tolerance=2)
    assert s.tp == 1 and s.fp == 1 and s.fn == 0
    assert s.precision == 0.5 and s.recall == 1.0

def test_clean_fixture_false_positive():
    fx = Fixture(name="clean", issues=[_issue("a.py", 1)], expected=[], clean=True)
    s = score_fixture(fx)
    assert s.fp == 1 and s.fn == 0 and s.precision == 0.0

def test_line_anchoring_and_corpus():
    fx = Fixture(name="a", issues=[_issue("a.py", 5)], expected=[Golden(file="a.py", line=5)])
    s = score_fixture(fx, valid_lines={"a.py": [5]})
    assert s.line_anchoring == 1.0
    corpus = score_corpus([fx, fx])
    assert corpus.tp == 2

# ---- checkpoint ----
def test_in_memory_checkpoint():
    st = InMemoryCheckpointStore()
    st.save(Checkpoint(session_id="s", checkpoint_id="1", state={"x": 1}))
    assert st.load("s", "1").state == {"x": 1}
    assert len(st.list("s")) == 1
    st.delete("s"); assert st.list("s") == []

def test_json_file_checkpoint_atomic(tmp_path):
    st = JsonFileCheckpointStore(tmp_path)
    st.save(Checkpoint(session_id="s", checkpoint_id="1", state={"a": 2}))
    st2 = JsonFileCheckpointStore(tmp_path)  # reload from disk
    assert st2.load("s", "1").state == {"a": 2}
    st2.delete("s"); assert st2.list("s") == []


# ---- chunker ----
def test_chunker():
    from agent.chunker import chunk_text, pack_units, estimate_tokens
    assert chunk_text("short", 100) == ["short"]
    big = "x" * 1000
    parts = chunk_text(big, 50)
    assert len(parts) > 1 and all(len(p) <= 50*4 for p in parts)
    pr = pack_units(["a"*10, "b"*10000, "c"*10], budget_tokens=100)
    assert pr.chunks and pr.too_large  # oversized unit reported honestly
