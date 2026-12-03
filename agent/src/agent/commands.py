"""
Bot commands + safety (ported from OpenReviewer `reviewcommands.ts`).

`@openrabbit review | resolve | ignore` (+ `go with A/B/C` for triage).
- **non-empty operator allowlist** (empty => disabled, fail-closed);
- **bot-loop prevention**: ignore own comments + bot identity + review markers;
- authorization is checked **programmatically before** any agent invocation;
  the model never decides authorization.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Sequence

from agent.reviewstate import REVIEW_MARKER, STICKY_TITLE


class Command(str, Enum):
    REVIEW = "review"
    RESOLVE = "resolve"
    IGNORE = "ignore"
    GO_WITH = "go_with"   # triage: `go with A` / `go with B` / `go with C`


@dataclass
class ParsedCommand:
    command: Command
    arg: Optional[str] = None        # e.g. "A"/"B"/"C" for GO_WITH
    raw: str = ""


def parse_command(text: str, bot_mention: str = "@openrabbit") -> Optional[ParsedCommand]:
    """Extract a bot command from comment text. Conclusion-first, fail-closed to None."""
    if not text:
        return None
    lowered = text.lower()
    mention = bot_mention.lower()
    # accept either explicit @mention or the `@bot` shorthand used in docs
    idx = lowered.find(mention)
    seg = lowered[idx + len(mention):] if idx != -1 else lowered

    for kw, cmd in (("review", Command.REVIEW), ("resolve", Command.RESOLVE), ("ignore", Command.IGNORE)):
        if kw in seg.split():
            return ParsedCommand(command=cmd, raw=text.strip())

    # triage decision: `go with A` / `go with B` / `go with C`
    import re
    m = re.search(r"\bgo\s+with\s+([abc])\b", lowered)
    if m:
        return ParsedCommand(command=Command.GO_WITH, arg=m.group(1).upper(), raw=text.strip())

    return None


def is_authorized(actor: str, allowlist: Sequence[str], *, require_allowlist: bool = True) -> bool:
    """Empty allowlist => disabled (fail-closed). Compare login case-insensitively."""
    allowed = [a.strip().lower() for a in allowlist if a and a.strip()]
    if require_allowlist and not allowed:
        return False
    if not allowed:
        return not require_allowlist
    return actor.strip().lower() in allowed


def is_bot_loop(
    *,
    author_login: str,
    bot_login: str,
    comment_body: str,
    is_bot_author: bool = False,
) -> bool:
    """True if this event should be ignored to prevent review/comment loops."""
    if is_bot_author:
        return True
    if author_login and bot_login and author_login.strip().lower() == bot_login.strip().lower():
        return True
    if REVIEW_MARKER in (comment_body or ""):
        return True
    if STICKY_TITLE in (comment_body or ""):
        return True
    return False
