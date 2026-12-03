"""
Incremental re-review + sticky idempotency (ported from OpenReviewer
`reviewstate.ts` + ai-code-reviewer sticky markers).

- sticky comment marker (`REVIEW_MARKER`) + hidden base64 state;
- stable sha256 **fingerprint** per finding (file + category + normalized message;
  line is tracked separately so moved lines still match → re-anchor);
- `diff_findings`: fresh / unchanged / outdated / resolved ("Resolved since last review");
- **anti-spoofing**: state is only read from the first line of OUR sticky comment,
  and SHA only from a strict `"sha":"..."` field on that first line;
- fail-open: unparseable state => full repost.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from agent.schemas.review_output import ReviewIssue

REVIEW_MARKER = "<!-- openrabbit:review -->"
STICKY_TITLE = "🤖 Agent · Code review"
STATE_OPEN = "<!-- openrabbit-state:"
STATE_CLOSE = "-->"


def _norm_msg(message: str) -> str:
    return re.sub(r"\s+", " ", (message or "").strip().lower())


def fingerprint(issue: ReviewIssue) -> str:
    """Stable identity, line-shift tolerant: file + category + normalized message."""
    cat = issue.category.value if issue.category else ""
    raw = f"{issue.file}\x00{cat}\x00{_norm_msg(issue.message)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass
class FindingState:
    fingerprint: str
    file: str
    line: int
    severity: str
    message: str


@dataclass
class ReviewState:
    sha: str = ""
    findings: List[FindingState] = field(default_factory=list)


@dataclass
class ReReviewDiff:
    fresh: List[ReviewIssue] = field(default_factory=list)        # new findings
    unchanged: List[ReviewIssue] = field(default_factory=list)    # same fp + same line
    outdated: List[ReviewIssue] = field(default_factory=list)     # same fp, line moved (re-anchored)
    resolved: List[FindingState] = field(default_factory=list)    # prev no longer present


def render_state(state: ReviewState) -> str:
    payload = {"sha": state.sha, "findings": [vars(f) for f in state.findings]}
    blob = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    return f"{STATE_OPEN} {blob} {STATE_CLOSE}"


def marker_line(sha: str = "") -> str:
    """First line of our sticky comment. SHA read only from here (anti-spoofing)."""
    return f'{REVIEW_MARKER} {json.dumps({"sha": sha})}'


_SHA_RE = re.compile(r'"sha"\s*:\s*"([^"]*)"')


def extract_sha(body: str) -> Optional[str]:
    """Read `"sha":"..."` ONLY from the first line of a sticky comment."""
    if not body:
        return None
    first = body.splitlines()[0] if body.splitlines() else ""
    if REVIEW_MARKER not in first:
        return None
    m = _SHA_RE.search(first)
    return m.group(1) if m else ""


def extract_state(body: str) -> Optional[ReviewState]:
    """Parse hidden base64 state. Unparseable => None (=> full repost, fail-open)."""
    if not body or REVIEW_MARKER not in body:
        return None
    m = re.search(re.escape(STATE_OPEN) + r"\s+([A-Za-z0-9+/=]+)\s+" + re.escape(STATE_CLOSE), body)
    if not m:
        return ReviewState(sha=extract_sha(body) or "", findings=[])
    try:
        payload = json.loads(base64.b64decode(m.group(1)).decode("utf-8"))
    except Exception:
        return ReviewState(sha=extract_sha(body) or "", findings=[])
    findings = [
        FindingState(
            fingerprint=f.get("fingerprint", ""),
            file=f.get("file", ""),
            line=int(f.get("line", 0) or 0),
            severity=f.get("severity", ""),
            message=f.get("message", ""),
        )
        for f in payload.get("findings", [])
        if isinstance(f, dict)
    ]
    return ReviewState(sha=str(payload.get("sha", "") or ""), findings=findings)


def diff_findings(
    prev: Optional[ReviewState],
    current: Sequence[ReviewIssue],
    *,
    line_shift_tolerance: int = 3,
) -> ReReviewDiff:
    """Classify current findings vs previous sticky state. Line-shift tolerant."""
    diff = ReReviewDiff()
    prev_findings = prev.findings if prev else []
    prev_by_fp = {f.fingerprint: f for f in prev_findings}
    cur_fps = set()

    for issue in current:
        fp = fingerprint(issue)
        cur_fps.add(fp)
        old = prev_by_fp.get(fp)
        if old is None:
            diff.fresh.append(issue)
        elif abs((old.line or 0) - issue.line) <= line_shift_tolerance:
            diff.unchanged.append(issue)
        else:
            diff.outdated.append(issue)  # same finding, re-anchored line

    for old in prev_findings:
        if old.fingerprint not in cur_fps:
            diff.resolved.append(old)

    return diff


def should_skip_idempotent(sticky_body: Optional[str], head_sha: str) -> bool:
    """Idempotent re-run: skip if our sticky already covers this head SHA."""
    sha = extract_sha(sticky_body or "")
    return bool(sha) and sha == head_sha


def render_resolved_section(resolved: Sequence[FindingState], language: str = "en") -> str:
    if not resolved:
        return ""
    title = "Resolved since last review" if language == "en" else "Desde la última revisión se resolvió"
    lines = [f"### ✅ {title}"]
    for f in resolved:
        lines.append(f"- `{f.file}:{f.line}` — {f.message}")
    return "\n".join(lines)
