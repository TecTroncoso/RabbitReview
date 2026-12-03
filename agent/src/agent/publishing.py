"""
Publishing policy (ported from ai-code-reviewer + OpenReviewer).

- **advisory-only**: always `event=COMMENT`, never `APPROVE`; sensitive => human sign-off;
- **`fail_on`**: `none` | `critical` (only gate CI on critical findings);
- **outputs**: `findings_count`, `critical_count`;
- **i18n**: `en` | `zh-CN` labels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence

from agent.schemas.review_output import ReviewIssue, Severity

ADVISORY_EVENT = "COMMENT"   # never APPROVE / REQUEST_CHANGES

# ---- i18n ----
STRINGS: Dict[str, Dict[str, str]] = {
    "en": {
        "title": "AI Code Review Summary",
        "findings": "finding(s)",
        "across": "across",
        "reviewed": "reviewed file(s)",
        "no_findings": "LGTM ✅",
        "top_issues": "Top issues",
        "skipped": "Skipped files",
        "token_usage": "Token usage",
        "human_signoff": "Sensitive change — human sign-off required",
        "advisory": "Advisory review; not an approval.",
        "resolved": "Resolved since last review",
        "skipped_excluded": "excluded", "skipped_binary": "binary", "skipped_deleted": "deleted",
        "skipped_too_large": "too large", "skipped_max_files": "over file cap", "skipped_llm_error": "review error",
    },
    "zh-CN": {
        "title": "AI 代码审查摘要",
        "findings": "个问题",
        "across": "涉及",
        "reviewed": "个已审查文件",
        "no_findings": "LGTM ✅",
        "top_issues": "主要问题",
        "skipped": "已跳过的文件",
        "token_usage": "Token 用量",
        "human_signoff": "敏感改动——需要人工审批",
        "advisory": "仅供参考，不构成批准。",
        "resolved": "自上次审查以来已解决",
        "skipped_excluded": "已排除", "skipped_binary": "二进制", "skipped_deleted": "已删除",
        "skipped_too_large": "过大", "skipped_max_files": "超出文件上限", "skipped_llm_error": "审查出错",
    },
}


def t(language: str, key: str) -> str:
    table = STRINGS.get(language, STRINGS["en"])
    return table.get(key, STRINGS["en"].get(key, key))


# ---- outputs / fail_on ----
@dataclass
class ReviewOutputs:
    findings_count: int = 0
    critical_count: int = 0

    def as_dict(self) -> Dict[str, int]:
        return {"findings_count": self.findings_count, "critical_count": self.critical_count}


def compute_outputs(issues: Sequence[ReviewIssue]) -> ReviewOutputs:
    return ReviewOutputs(
        findings_count=len(issues),
        critical_count=sum(1 for i in issues if i.severity == Severity.CRITICAL),
    )


def maybe_fail(issues: Sequence[ReviewIssue], fail_on: str = "none") -> bool:
    """Return True if CI should be failed. `none` => never; `critical` => any critical."""
    if fail_on != "critical":
        return False
    return any(i.severity == Severity.CRITICAL for i in issues)


# ---- summary rendering ----
def render_summary(
    issues: Sequence[ReviewIssue],
    *,
    files_reviewed: int = 0,
    skipped: Dict[str, int] | None = None,
    language: str = "en",
    human_signoff_required: bool = False,
    token_usage: str = "",
    truncation_note: str = "",
    max_top: int = 5,
) -> str:
    """Sticky summary: severity counts, top-N, skipped, token usage, advisory note."""
    lang = language if language in STRINGS else "en"
    counts = {s.value: sum(1 for i in issues if i.severity == s) for s in Severity}
    lines: List[str] = [f"## {t(lang, 'title')}", ""]
    if not issues:
        lines.append(t(lang, "no_findings"))
    else:
        lines.append(f"**{len(issues)}** {t(lang, 'findings')} {t(lang, 'across')} **{files_reviewed}** {t(lang, 'reviewed')}.")
        lines.append("")
        lines.append("| critical | high | medium | low | info |")
        lines.append("|---|---|---|---|---|")
        lines.append(f"| {counts['critical']} | {counts['high']} | {counts['medium']} | {counts['low']} | {counts['info']} |")
        lines.append("")
        lines.append(f"### {t(lang, 'top_issues')}")
        from agent.precision import severity_rank
        ranked = sorted(issues, key=lambda i: (-severity_rank(i.severity), -i.confidence, i.file, i.line))
        for i in ranked[:max_top]:
            lines.append(f"- `{i.file}:{i.line}` **{i.severity.value}** — {i.message}")
    if human_signoff_required:
        lines += ["", f"⚠️ {t(lang, 'human_signoff')}"]
    if skipped:
        lines += ["", f"### {t(lang, 'skipped')}"]
        for k, v in skipped.items():
            if v:
                lines.append(f"- {k}: {v}")
    if truncation_note:
        lines += ["", truncation_note]
    if token_usage:
        lines += ["", f"_{t(lang, 'token_usage')}: {token_usage}_"]
    lines += ["", f"_{t(lang, 'advisory')}_"]
    return "\n".join(lines)
