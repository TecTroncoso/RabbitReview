"""
Environment helpers + name-drift normalization (Phase 5).

Many open-rabbit knobs have inconsistent names across `.env.example`, code, and
docs. These readers accept canonical + alias names so a single setting works
everywhere. Strict/fail-closed on unknown numeric values.
"""

from __future__ import annotations

import os
from typing import Optional, Sequence

_TRUTHY = {"1", "true", "yes", "on", "y", "t"}
_FALSY = {"0", "false", "no", "off", "n", "f", ""}


def env_str(names: Sequence[str], default: Optional[str] = None) -> Optional[str]:
    """First non-empty env among `names`, else default."""
    for name in names:
        v = os.getenv(name)
        if v is not None and v.strip() != "":
            return v
    return default


def env_flag(names: Sequence[str], default: bool = False) -> bool:
    """Boolean env across aliases. Strict `1/true/yes/on`; unknown -> default."""
    raw = env_str(names)
    if raw is None:
        return default
    v = raw.strip().lower()
    if v in _TRUTHY:
        return True
    if v in _FALSY:
        return False
    return default


def env_int(names: Sequence[str], default: int, minimum: Optional[int] = None) -> int:
    raw = env_str(names)
    if raw is None:
        return default
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return default  # fail-closed: bad override -> default
    if minimum is not None:
        n = max(minimum, n)
    return n


def env_float(names: Sequence[str], default: float) -> float:
    raw = env_str(names)
    if raw is None:
        return default
    try:
        f = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return f


# ---- canonical + alias names ----
def kb_enabled(default: bool = False) -> bool:
    return env_flag(["ENABLE_KB", "KB_ENABLED"], default=default)


def kb_service_url(default: str = "http://localhost:8000") -> str:
    return env_str(["KB_SERVICE_URL", "KNOWLEDGE_BASE_URL"], default=default) or default


def llm_model(default: Optional[str] = None) -> Optional[str]:
    return env_str(["LLM_MODEL", "OPENAI_MODEL", "ANTHROPIC_MODEL", "OPENROUTER_MODEL"], default=default)


def database_url(default: Optional[str] = None) -> Optional[str]:
    return env_str(["DATABASE_URL", "DB_URL"], default=default)
