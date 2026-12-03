"""
Redis-backed TaskRepository (Phase 5).

Same public surface as `TaskRepository`, but persists task records as JSON in
Redis (survives restart; shared across processes). `redis` is an OPTIONAL lazy
dependency. Use `make_task_repository()` which falls back to in-memory.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

KEY_PREFIX = "openrabbit:tasks"


def _now() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


class RedisTaskRepository:
    """Redis JSON-per-task store. Falls back gracefully on errors."""

    def __init__(self, redis_url: str, redis_client=None):
        self.redis_url = redis_url
        self._client = redis_client or self._connect(redis_url)

    @staticmethod
    def _connect(url: str):
        import redis  # optional dependency
        return redis.Redis.from_url(url, decode_responses=True)

    def _key(self, task_id: str) -> str:
        return f"{KEY_PREFIX}:{task_id}"

    def _put(self, task_id: str, task: Dict[str, Any]) -> Dict[str, Any]:
        self._client.set(self._key(task_id), json.dumps(task))
        return task

    def _get(self, task_id: str) -> Optional[Dict[str, Any]]:
        raw = self._client.get(self._key(task_id))
        return json.loads(raw) if raw else None

    def create_review_task(self, task_id: str, owner: str, repo: str, pr_number: int) -> Dict[str, Any]:
        task = {"status": "pending", "owner": owner, "repo": repo, "pr_number": pr_number,
                "created_at": _now(), "completed_at": None, "result": None, "error": None}
        return self._put(task_id, task)

    def update_status(self, task_id: str, status: str) -> Optional[Dict[str, Any]]:
        task = self._get(task_id)
        if not task:
            return None
        task["status"] = status
        return self._put(task_id, task)

    def complete_task(self, task_id: str, result: Any) -> Optional[Dict[str, Any]]:
        task = self._get(task_id)
        if not task:
            return None
        task.update(status="completed", result=result, completed_at=_now(), error=None)
        return self._put(task_id, task)

    def fail_task(self, task_id: str, error: str) -> Optional[Dict[str, Any]]:
        task = self._get(task_id)
        if not task:
            return None
        task.update(status="failed", error=error, completed_at=_now())
        return self._put(task_id, task)

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        return self._get(task_id)

    def list_tasks(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for key in self._client.scan_iter(f"{KEY_PREFIX}:*"):
            raw = self._client.get(key)
            if raw:
                try:
                    out.append(json.loads(raw))
                except Exception:
                    continue
        return out

    def delete_task(self, task_id: str) -> bool:
        return bool(self._client.delete(self._key(task_id)))


def make_task_repository(redis_url: Optional[str] = None):
    """Factory: Redis-backed if `REDIS_URL` + `redis` available, else in-memory."""
    import os
    url = redis_url or os.getenv("REDIS_URL")
    if url:
        try:
            return RedisTaskRepository(url)
        except Exception:
            pass
    from .task_repository import task_repository
    return task_repository
