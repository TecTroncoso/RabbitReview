# open-rabbit-backend

FastAPI orchestration layer. Thin HTTP handlers; business logic in `services/`.
uv workspace member `open-rabbit-backend`, src-layout `src/backend`, Python **>=3.13**.

## Run

```bash
uv sync
alembic upgrade head            # schema; set USE_ALEMBIC=1 + SKIP_DB_CREATE_ALL=1 to skip create_all
uv run uvicorn backend.main:app --port 8000   # NOTE: `backend.main:app`, NOT `main:app`
# or `uv run backend`
```

## Routers (`routes/available_routers`)

- `/bot` — `POST /bot/review`, `/bot/create-unit-tests`, `/bot/generate-pr-tests`, task status, `/bot/health`.
- `/feedback` — `POST /feedback/review/pr`, status/result, `/feedback/comment`.
- `/events`, `/users`, `/user-feedback` (`POST /user-feedback/submit` → KB learning).

## Review result (`ReviewService.execute_review`)

`status`, `review_output`, `formatted_review`, `formatting_stats`, **`event="COMMENT"`**,
**`findings_count`, `critical_count`, `fail_on_triggered`**, `risk_tier`,
`human_signoff_required`, `truncation_note`, `files_reviewed`, …

## Services

`ReviewService`, `UnitTestService`, `GitHubCommentService`, `TaskRepository`
(in-memory; `RedisTaskRepository` + `make_task_repository` for `REDIS_URL`),
`create_supervisor`, SQLAlchemy + Alembic + PostgreSQL (SQLite fallback `sqlite:///./test.db`).

## Env (subset; `agent.env` normalizes aliases)

`LLM_PROVIDER`, `LLM_MODEL`, `DATABASE_URL`/`DB_URL`, `SQLALCHEMY_DATABASE_URL`,
`ENABLE_KB`/`KB_ENABLED`, `KB_SERVICE_URL`, `E2B_API_KEY`, `BOT_URL`, `BACKEND_URL`,
`FAIL_ON`, `SKIP_DB_CREATE_ALL`, `USE_ALEMBIC`, `REDIS_URL`, `PORT`, `HOST`.
