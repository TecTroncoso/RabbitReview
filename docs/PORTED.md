# Ported from OpenReviewer + ai-code-reviewer → RabbitReview

`RabbitReview` (`open-rabbit`) is the base. We ported the **best** of two sibling projects
**additively** (nothing removed); everything below is implemented and covered by tests where pure.

Legend: ✅ implemented + tested · 🔌 wired in real flow · 🟡 provided/not wired · ⏳ needs runtime services

## Fase 0 — base sanitation (bugs verified, fixed)
✅ `from pipeline import AnalysisPipeline` → `agent.parsers.pipeline` ·
✅ `agent.types` → `agent.schemas.common` ·
✅ `from main import app` → `backend.main` (src-layout) ·
✅ `kb_filter.py` + `reducer.py` rewritten vs real `ReviewIssue`; `FilterResult`; async `KBFilter` ·
✅ `datetime.utcnow()` → `datetime.now(timezone.utc)` ·
✅ `server.py` · ✅ `hybrid_search` · ✅ pytest scaffold.

## Fase 1 — precision / anti-noise
- ✅ `agent/precision.py`: `clamp_confidence`, `apply_confidence_floor`, `filter_findings`, `dedupe file:line:category` keep-strongest, stable sort, honest `FilterStats`, `is_anchorable`/`filter_anchorable`, `classify_risk_tier`, `wrap_untrusted`+`INJECTION_GUARD`, `estimate_tokens`, `render_truncation_note`.
- ✅ `agent/judge.py` + 🔌 `CodeReviewAgent.enable_judge`.
- ✅ `agent/security_pass.py` + 🔌 `enable_security_pass`.
- 🔌 risk tier → `SupervisorOutput.risk_tier/human_signoff_required`.
- 🔌 `confidence_floor=0.5` in `ResultAggregator._deduplicate_issues`; env `REVIEW_CONFIDENCE_FLOOR`/`MIN_CONFIDENCE`.
- 🔌 line anchoring + `valid_lines` + **422 retry** (`bot/comment.ts`, nothing silently dropped).
- 🔌 `truncation_note`.
- ✅ `KBFilter` + `apply_kb_filter` + 🔌 `_node_aggregate`.
- ✅ `agent/blast_radius.py`.

## Fase 2 — LLM robustness / chunking / config
- ✅ `agent/llm_errors.py`: `LLMError`, `classify_llm_error`, `with_retry`, `scrub_secrets`.
- ✅ `agent/structured.py` + 🔌 `enable_structured_repair`, `_last_parse_ok`, accept `{"issues":[]}`.
- 🔌 per-unit `llm_error`, `map_with_concurrency`, `_safe_review`.
- ✅ `agent/concurrency.py`. ✅ `agent/chunker.py`. ✅ `agent/path_filter.py`.
- ✅ `agent/review_config.py`. ✅ `agent/guidelines.py`. ✅ injection fencing.
- 🔌 `agent/env.py` aliases; `kb_enabled`, `llm_model`, `kb_service_url`, `database_url`; `REVIEW_CONFIDENCE_FLOOR`, `MIN_CONFIDENCE`, `FAIL_ON`.

## Fase 3 — publishing / UX / idempotency
- ✅ `agent/reviewstate.py` + `bot/src/utils/reviewstate.ts`; 🔌 sticky + idempotency + upsert in `/trigger-review`.
- ✅ `agent/suggestion.py`. ✅ `agent/commands.py` + 🔌 `manualReview.ts`.
- ✅ `agent/publishing.py`; 🔌 `event=COMMENT`; `fail_on`; outputs; i18n; `ADVISORY_EVENT`.
- 🔌 `ReviewService` `event/findings_count/critical_count/fail_on_triggered/risk_tier/truncation_note`.

## Fase 4 — advanced agents + learning
- ✅ `agent/autofix.py`. ✅ `agent/triage.py`. ✅ `agent/tool_prepass.py`.
- 🔌 KB read `GET /learnings/search`; `GET /learnings/hybrid`; `repo` filter.
- 🔌 `POST /user-feedback/submit` → `KBClient.add_learning` (fail-open).
- ✅ `hybrid_search`. 🟡 auto-fix / triage not connected to live sandbox+bot commit.

## Fase 5 — reliability / base / CI
- ✅ `agent/env.py`. ✅ `agent/evalharness.py` + `EVAL_STRICT`. ✅ `agent/checkpoint.py`.
- 🔌 `_create_checkpointer` `CHECKPOINT_BACKEND=postgres` + `PostgresSaver` + fallback. ⏳ needs `langgraph-checkpoint-postgres`.
- 🔌 `SKIP_DB_CREATE_ALL`/`USE_ALEMBIC`; `alembic`. ⏳ needs DB.
- 🔌 `RedisTaskRepository`, `make_task_repository`. ⏳ needs `redis`.
- ✅ `ci.yml` (`pull_request`, **not** `pull_request_target`, `contents: read`, `EVAL_STRICT`, tsc + npm test).
- ✅ `LICENSE` MIT. ✅ `agent/README`, `backend/README`. ✅ `.env.example` normalized.
- ✅ scrub secrets in `log_with_data`. ✅ `pull_request_target` absent. ✅ `getRouter` guard.

## Saneamiento también
`apply_kb_filter` wired · `owner/repo` · `openai_api_key` · `hybrid` fallback · `Redis`/`Postgres` optional extras ·
`confidence_floor` env · `max_tokens_per_call` + `chunker` · `event=COMMENT` · `fail_on` · outputs · `issues.opened` + `getRouter`.

See `README.md`, `agent/README.md`, `backend/README.md`, `.env.example`, `docs/CHANGELOG.md`.
