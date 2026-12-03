"""
Bug triage — three distinct readings (ported from OpenReviewer `triage.ts`).

When a bug is filed, produce **three genuinely different readings** (A/B/C:
root cause → plain fix → technical → effort/risk → test plan → files), then a
human picks `go with A/B/C`. Strict output contract, fail-closed. Effort-L gate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import List, Optional

EFFORT_L_GATE = {"L"}  # large-effort readings require explicit `--force-large`


@dataclass
class TriageReading:
    key: str                      # "A" | "B" | "C"
    title: str
    root_cause: str = ""
    plain_fix: str = ""
    technical: str = ""
    effort: str = ""              # S | M | L
    risk: str = ""
    test_plan: str = ""
    files: List[str] = field(default_factory=list)


TRIAGE_SCHEMA_HINT = (
    'JSON only: {"readings":[{"key":"A"|"B"|"C","title","root_cause","plain_fix",'
    '"technical","effort":"S"|"M"|"L","risk","test_plan","files":[...]}]}. '
    "Exactly three genuinely different readings."
)


def parse_readings(raw: str) -> List[TriageReading]:
    """Parse three readings. Fail-closed to []."""
    if not raw:
        return []
    text = raw.replace("\x00", "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return []
    try:
        obj = json.loads(text[start:end + 1])
    except (json.JSONDecodeError, ValueError):
        return []
    readings_raw = obj.get("readings", []) if isinstance(obj, dict) else []
    if not isinstance(readings_raw, list):
        return []
    out: List[TriageReading] = []
    for r in readings_raw:
        if not isinstance(r, dict):
            continue
        key = str(r.get("key", "")).upper()
        if key not in ("A", "B", "C"):
            continue
        out.append(TriageReading(
            key=key,
            title=str(r.get("title", "") or ""),
            root_cause=str(r.get("root_cause", "") or ""),
            plain_fix=str(r.get("plain_fix", "") or ""),
            technical=str(r.get("technical", "") or ""),
            effort=str(r.get("effort", "") or "").upper(),
            risk=str(r.get("risk", "") or ""),
            test_plan=str(r.get("test_plan", "") or ""),
            files=[str(x) for x in (r.get("files") or []) if isinstance(x, str)],
        ))
    # keep one per key, ordered A,B,C
    by_key = {r.key: r for r in out}
    return [by_key[k] for k in ("A", "B", "C") if k in by_key]


def needs_force_large(reading: TriageReading) -> bool:
    return reading.effort in EFFORT_L_GATE


def render_triage_comment(readings: List[TriageReading], bot_mention: str = "@openrabbit") -> str:
    if not readings:
        return "Couldn't produce three readings."
    lines = ["## 🐛 Bug triage — three readings", ""]
    for r in readings:
        lines += [
            f"### Reading {r.key}: {r.title}",
            f"- **Root cause:** {r.root_cause}",
            f"- **Plain fix:** {r.plain_fix}",
            f"- **Technical:** {r.technical}",
            f"- **Effort:** {r.effort or '?'} · **Risk:** {r.risk}",
            f"- **Test plan:** {r.test_plan}",
        ]
        if r.files:
            lines.append(f"- **Files:** {', '.join('`'+f+'`' for f in r.files)}")
        if needs_force_large(r):
            lines.append("- ⚠️ **Large effort** — needs `--force-large`.")
        lines.append("")
    keys = " / ".join(f"`go with {r.key}`" for r in readings)
    lines.append(f"Reply {keys} (a human picks; {bot_mention} never merges).")
    return "\n".join(lines)
