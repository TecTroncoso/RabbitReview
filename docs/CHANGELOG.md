# Changelog — RabbitReview

## Unreleased — rename to **RabbitReview** + port best-of OpenReviewer/ai-code-reviewer

### Renamed
- Project/product **RabbitReview → RabbitReview**; GitHub repo slug suggested `RabbitReview`.
- **Not renamed (to avoid breaking runtime):** packages `open-rabbit`, `open-rabbit-agent`,
  `open-rabbit-backend`, `open-rabbit-knowledge-base`, Python modules `agent`/`backend`/`knowledge_base`,
  `@openrabbit` bot mention, `openrabbit:review` marker, `REVIEW_*`/`KB_*`/`ENABLE_*` env names,
  `/user-feedback`, `/feedback`, `/bot`, `auto-fix/*`, `go with A/B/C`, `open-rabbit-auth`.

### Added (phases 0–5)
See `docs/PORTED.md`. Highlights:
- `agent.precision`, `agent.judge`, `agent.security_pass`, `agent.structured`, `agent.blast_radius`,
  `agent.supervisor.kb_filter`, `agent.supervisor.reducer`, `agent.llm_errors`, `agent.concurrency`,
  `agent.chunker`, `agent.path_filter`, `agent.review_config`, `agent.guidelines`, `agent.reviewstate`,
  `agent.suggestion`, `agent.commands`, `agent.publishing`, `agent.autofix`, `agent.triage`,
  `agent.tool_prepass`, `agent.chunker`, `agent.env`, `agent.evalharness`, `agent.checkpoint`.
- `agent.services.kb_client` KB read; `knowledge_base` `GET /learnings/hybrid`; `hybrid_search`.
- backend `POST /user-feedback/submit`; `ReviewService` outputs; `RedisTaskRepository`.
- bot `reviewstate.ts`; advisory `event=COMMENT`; 422 retry; sticky; commands; `getRouter` guard.
- `SKIP_DB_CREATE_ALL`/`USE_ALEMBIC`; `CHECKPOINT_BACKEND=postgres`; `REDIS_URL`.
- CI `.github/workflows/ci.yml`; `LICENSE`; docs.

### Verification
`pytest agent/tests` **93 passed**; `bot tsc --noEmit` `0`; `npm test` green; `compileall` clean.
Not run: live LLM/E2B/ES/Redis/Postgres/GitHub; `uv sync`; `npm ci` (bot tested); `alembic upgrade head`.
