"""
Deterministic tool pre-pass (ported from OpenReviewer `tools.ts` "Codacy inversion").

External linters/scanners (gitleaks / ast-grep / golangci-lint / …) emit
**candidates**, not findings. They are diff-scoped, CI-deduped, and only
*injected as context*; the LLM still judges. Code-executing tools are
**double-gated** (opt-in + repo trust) to avoid RCE. Pure merge logic here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory


@dataclass
class ToolCandidate:
    tool: str
    file: str
    line: int
    message: str
    rule_id: Optional[str] = None
    severity: Severity = Severity.MEDIUM
    category: IssueCategory = IssueCategory.BEST_PRACTICE
    end_line: Optional[int] = None


def to_issue(c: ToolCandidate) -> ReviewIssue:
    return ReviewIssue(
        file=c.file, line=max(1, c.line), severity=c.severity, message=c.message,
        category=c.category, rule_id=f"{c.tool}:{c.rule_id}" if c.rule_id else c.tool,
        end_line=c.end_line,
    )


def diff_scope(candidates: Sequence[ToolCandidate], changed_lines: Dict[str, List[int]]) -> List[ToolCandidate]:
    """Keep only candidates on changed (diff) lines for changed files."""
    out: List[ToolCandidate] = []
    for c in candidates:
        allowed = changed_lines.get(c.file)
        if allowed is None:
            continue
        if c.line in allowed or (c.end_line and any(l in allowed for l in range(c.line, (c.end_line or c.line) + 1))):
            out.append(c)
    return out


def ci_dedupe(candidates: Sequence[ToolCandidate]) -> List[ToolCandidate]:
    """Dedupe candidates that duplicate a CI finding: same file+line+rule+message."""
    seen = set()
    out: List[ToolCandidate] = []
    for c in candidates:
        key = (c.file, c.line, (c.rule_id or "").lower(), c.message.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def merge_tool_candidates(
    tool_results: Dict[str, List[ToolCandidate]],
    *,
    changed_lines: Optional[Dict[str, List[int]]] = None,
) -> List[ReviewIssue]:
    """Flatten + diff-scope + CI-dedupe external-tool candidates into issues."""
    flat: List[ToolCandidate] = [c for cs in tool_results.values() for c in cs]
    if changed_lines is not None:
        flat = diff_scope(flat, changed_lines)
    flat = ci_dedupe(flat)
    return [to_issue(c) for c in flat]


def render_candidates_context(issues: Sequence[ReviewIssue], max_items: int = 40) -> str:
    """Render tool candidates as injected context for the LLM (not auto-posted)."""
    if not issues:
        return ""
    lines = ["**Deterministic tool candidates (verify before reporting; not findings):**"]
    for i in issues[:max_items]:
        lines.append(f"- `{i.file}:{i.line}` [{i.rule_id}] {i.message}")
    if len(issues) > max_items:
        lines.append(f"- … +{len(issues) - max_items} more")
    return "\n".join(lines)
