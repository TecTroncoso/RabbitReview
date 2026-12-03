# open-rabbit-agent

Multi-agent code-review engine (LangGraph supervisor + tree-sitter static analysis +
E2B sandbox + Knowledge Base + multi-LLM + Langfuse).

## Package

`open-rabbit-agent`, src-layout `src/agent`, Python **>=3.13**, **uv** workspace member.

## Quick start

```bash
uv sync                      # at repo root (workspace); or `uv sync --extra persistence`
uv run pytest agent/tests    # test suite (88+ tests; pure + injectable, no network)
uv run python -m agent       # not a CLI; embed `SupervisorAgent`
```

## Public API

`SupervisorAgent`, `SupervisorConfig`, `ReviewRequest`, `FileInfo`, `ReviewOutput`,
`ReviewIssue`, `Severity`, `IssueCategory`, `KBContext`, `SupervisorOutput`, …

## Precision layer (ported from OpenReviewer + ai-code-reviewer)

- `agent.precision` — confidence floor, severity, dedupe, honest caps, anchoring, **risk tier**, injection fencing, `estimate_tokens`, `render_truncation_note`.
- `agent.judge` — grounded **adversarial judge** (refute-or-drop, fail-open); `CodeReviewAgent.enable_judge`.
- `agent.security_pass` — **dedicated security pass**; `CodeReviewAgent.enable_security_pass`.
- `agent.structured` — `REVIEW_OUTPUT_SCHEMA`, validate + **repair**; `CodeReviewAgent.enable_structured_repair`.
- `agent.blast_radius` — changed-symbol **callers**.
- `agent.supervisor.kb_filter` — `KBFilter` (KB learnings, fail-open) + `apply_kb_filter`.
- `agent.supervisor.reducer` — `Reducer`.
- `agent.llm_errors` — `LLMError`, `classify_llm_error`, `with_retry`, `scrub_secrets`.
- `agent.concurrency` — `map_with_concurrency`.
- `agent.path_filter` — include/exclude, defaults, `max_files`, honest skips.
- `agent.review_config` — `ReviewConfig`, `merge_config`, `warnings_of`.
- `agent.guidelines` — `CLAUDE.md`/`AGENTS.md`, size cap, **anti-poisoning**.
- `agent.reviewstate` — sticky `REVIEW_MARKER`, fingerprint, **incremental**, idempotent.
- `agent.suggestion`, `agent.commands`, `agent.publishing`, `agent.autofix`, `agent.triage`, `agent.tool_prepass`.
- `agent.chunker`, `agent.env`, `agent.evalharness`, `agent.checkpoint`.

## Env (subset; `agent.env` normalizes aliases)

`LLM_PROVIDER`, `LLM_MODEL` (aliases `OPENAI_MODEL/ANTHROPIC_MODEL/OPENROUTER_MODEL`),
`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `E2B_API_KEY`, `E2B_TEMPLATE_ID`,
`ENABLE_KB` / `KB_ENABLED`, `KB_SERVICE_URL` / `KNOWLEDGE_BASE_URL`, `ELASTICSEARCH_URL`,
`ENABLE_CHECKPOINTING`, `CHECKPOINT_BACKEND=memory|postgres`, `CHECKPOINT_DB_URL`,
`REVIEW_CONFIDENCE_FLOOR` / `MIN_CONFIDENCE`, `FAIL_ON`, `EVAL_STRICT`.
