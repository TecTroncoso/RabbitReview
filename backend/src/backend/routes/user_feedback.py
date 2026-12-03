"""
User-feedback → Knowledge Base (Phase 4.4).

The bot POSTs `/user-feedback/submit`. We convert feedback into a KB learning
(`KBClient.add_learning` → knowledge-base `POST /learnings`). **Fail-open**:
KB outages never break the caller. Markers like `[correction]` / `[false_positive]`
are preserved so `KBFilter` can down-rank previously rejected suggestions.
"""

import os
from typing import Any, Dict

from fastapi import APIRouter

from agent.services.kb_client import KBClient
from agent.logging_config import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/user-feedback", tags=["user-feedback"])


def _learning_from_feedback(fb: Dict[str, Any]) -> Dict[str, Any]:
    user_feedback = (fb.get("user_feedback") or fb.get("feedback") or "").strip()
    ai_comment = (fb.get("ai_comment") or "").strip()
    feedback_type = fb.get("feedback_type") or "reply"

    learning = user_feedback or f"[{feedback_type}] (no text)"
    if ai_comment and ai_comment not in learning:
        learning = f"{learning}\n\nIn response to: {ai_comment[:500]}"

    owner = fb.get("owner")
    repo = fb.get("repo")
    pr = None
    if owner and repo and fb.get("pr_number") is not None:
        pr = f"{owner}/{repo}#{fb.get('pr_number')}"

    file_ref = fb.get("file_path")
    if file_ref and fb.get("line_number"):
        file_ref = f"{file_ref}:{fb.get('line_number')}"

    learnt_from = fb.get("github_user") or fb.get("user")

    return {
        "learning": learning,
        "learnt_from": learnt_from,
        "pr": pr,
        "file": file_ref,
    }


@router.post("/submit")
async def submit_user_feedback(feedback: Dict[str, Any]) -> Dict[str, Any]:
    """Accept bot feedback and store a KB learning. Never 5xx on KB failure."""
    fb = feedback or {}
    payload = _learning_from_feedback(fb)

    # Phase E (4.4): use `FeedbackProcessor` to extract a STRUCTURED learning.
    # `use_mock` when no LLM key; falls back to our composed payload.
    try:
        import asyncio
        from agent.subagents.feedback_agent import FeedbackProcessor
        use_mock = not (os.getenv("OPENAI_API_KEY") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("LLM_API_KEY"))
        processor = FeedbackProcessor(use_mock=use_mock)
        extracted = await asyncio.to_thread(
            processor.process_feedback,
            ai_comment=fb.get("ai_comment", "") or "",
            feedback_type=fb.get("feedback_type", "reply") or "reply",
            user_feedback=fb.get("user_feedback") or fb.get("feedback"),
            reaction_type=fb.get("reaction_type") or fb.get("reaction"),
            file_path=fb.get("file_path"),
            owner=fb.get("owner", "") or "",
            repo=fb.get("repo", "") or "",
        )
        if isinstance(extracted, dict) and extracted.get("should_create_learning") and extracted.get("learning"):
            payload["learning"] = extracted["learning"]
            if extracted.get("learnt_from"):
                payload["learnt_from"] = extracted["learnt_from"]
    except Exception as e:
        logger.warning(f"FeedbackProcessor failed, using composed learning (fail-open): {e}")

    try:
        kb = KBClient()
        task_id = await kb.add_learning(**payload)
        try:
            await kb.close()
        except Exception:
            pass
        return {"success": True, "id": task_id, "received": list(fb.keys())}
    except Exception as e:
        logger.warning(f"KB add_learning failed (fail-open): {e}")
        return {"success": False, "id": None, "error": "kb_unavailable"}


def _feedback_alias() -> None:  # pragma: no cover
    ...
