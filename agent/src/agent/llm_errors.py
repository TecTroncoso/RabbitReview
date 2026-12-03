"""
LLM error classification + retry (ported from ai-code-reviewer `http.ts`/`retry.ts`
+ OpenReviewer fail-closed posture).

- classify provider errors into a retryable taxonomy;
- `with_retry`: retry ONLY retryable errors, full-jitter exponential backoff;
- `scrub_secrets`: redact API keys/tokens from error strings before logging.
"""

from __future__ import annotations

import asyncio
import random
import re
from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Callable, Optional, TypeVar


T = TypeVar("T")


class LLMErrorKind(str, Enum):
    AUTH = "auth"                 # 401/403 — not retryable
    RATE_LIMIT = "rate_limit"     # 429 — retryable
    TIMEOUT = "timeout"           # 408 / network timeout — retryable
    SERVER = "server"             # 5xx — retryable
    BAD_RESPONSE = "bad_response" # malformed output / JSON — retryable once by caller; not transport-retryable
    NETWORK = "network"           # connection errors — retryable
    CONFIG = "config"             # missing key/base_url — not retryable


RETRYABLE = {LLMErrorKind.RATE_LIMIT, LLMErrorKind.TIMEOUT, LLMErrorKind.SERVER, LLMErrorKind.NETWORK}


@dataclass
class LLMError(Exception):
    kind: LLMErrorKind
    message: str
    retryable: bool = False
    status: Optional[int] = None

    def __str__(self) -> str:
        return f"[{self.kind.value}] {scrub_secrets(self.message)}"


def classify_llm_error(exc: BaseException) -> LLMError:
    """Map an arbitrary exception into an LLMError."""
    if isinstance(exc, LLMError):
        return exc
    msg = scrub_secrets(str(exc) or type(exc).__name__)
    status = getattr(exc, "status", None) or getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()

    if status in (401, 403) or "unauthorized" in msg.lower() or "forbidden" in msg.lower() or "api key" in msg.lower():
        kind = LLMErrorKind.AUTH
    elif status == 429 or "rate limit" in msg.lower() or "rate_limit" in msg.lower() or "too many requests" in msg.lower():
        kind = LLMErrorKind.RATE_LIMIT
    elif status == 408 or "timeout" in name or "timeout" in msg.lower() or "timed out" in msg.lower():
        kind = LLMErrorKind.TIMEOUT
    elif isinstance(status, int) and status >= 500:
        kind = LLMErrorKind.SERVER
    elif "connection" in name or "network" in msg.lower() or "connection" in msg.lower() or "dns" in msg.lower():
        kind = LLMErrorKind.NETWORK
    elif isinstance(status, int) and status >= 400:
        kind = LLMErrorKind.BAD_RESPONSE
    else:
        kind = LLMErrorKind.BAD_RESPONSE

    return LLMError(kind=kind, message=msg, retryable=(kind in RETRYABLE), status=status if isinstance(status, int) else None)


_SECRET_PATTERNS = [
    re.compile(r"(sk-[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9._\-]{8,})", re.IGNORECASE),
    re.compile(r"(x-api-key\s*[:=]\s*[A-Za-z0-9._\-]{4,})", re.IGNORECASE),
    re.compile(r"((?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._\-]{4,}['\"]?)", re.IGNORECASE),
    re.compile(r"(gh[pousr]_[A-Za-z0-9]{20,})"),
    re.compile(r"(AKIA[0-9A-Z]{16})"),
]


def scrub_secrets(text: str, max_len: int = 200) -> str:
    """Redact secrets and truncate error detail (matches reference 200-char cap)."""
    if not text:
        return ""
    out = text
    for rx in _SECRET_PATTERNS:
        out = rx.sub("[REDACTED]", out)
    out = out.replace("\x00", "")
    if len(out) > max_len:
        out = out[:max_len] + "…"
    return out


async def with_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    max_retries: int = 3,
    base_ms: int = 500,
    cap_ms: int = 8000,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rand: Callable[[], float] = random.random,
) -> T:
    """Retry only retryable LLMErrors with full-jitter exponential backoff."""
    attempt = 0
    while True:
        try:
            return await fn()
        except Exception as exc:  # noqa: BLE001 - classify then decide
            err = classify_llm_error(exc)
            if not err.retryable or attempt >= max_retries:
                raise err
            # full jitter: sleep in [0, min(cap, base * 2**attempt)]
            ceiling = min(cap_ms, base_ms * (2 ** attempt))
            delay_ms = rand() * ceiling
            await sleep(delay_ms / 1000.0)
            attempt += 1
