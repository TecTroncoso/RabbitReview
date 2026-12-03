"""
Structured output + repair (ported from ai-code-reviewer).

- `REVIEW_OUTPUT_SCHEMA`: JSON Schema for `{"issues":[...]}`;
- `validate_review_output`: pure validation -> (issues_dicts, errors);
- `render_repair_message`: one-shot repair user message;
- `additionalProperties` discipline; clamp confidence; drop malformed findings honestly.

open-rabbit's `CodeReviewAgent` builds `ReviewIssue`s; this layer validates the
raw LLM JSON *before* constructing them, and supports a single repair retry.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from agent.precision import clamp_confidence

SEVERITIES = ["critical", "high", "medium", "low", "info"]
CATEGORIES = [
    "security", "bug", "performance", "maintainability", "style",
    "best_practice", "documentation", "error_handling", "testing", "complexity",
]

ISSUE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["file", "line", "severity", "message", "confidence"],
    "properties": {
        "file": {"type": "string", "minLength": 1},
        "line": {"type": "integer", "minimum": 1},
        "severity": {"type": "string", "enum": SEVERITIES},
        "message": {"type": "string", "minLength": 1},
        "suggestion": {"type": ["string", "null"]},
        "category": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
        "end_line": {"type": ["integer", "null"], "minimum": 1},
        "code_snippet": {"type": ["string", "null"]},
        "suggested_code": {"type": ["string", "null"]},
        "rule_id": {"type": ["string", "null"]},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}

REVIEW_OUTPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["issues"],
    "properties": {"issues": {"type": "array", "items": ISSUE_SCHEMA}},
}

SCHEMA_NAME = "report_findings"


def _coerce_line(v: Any) -> Optional[int]:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 1 else None


def validate_review_output(raw: Any, *, default_file: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Validate parsed JSON. Returns (clean_issue_dicts, errors).

    Malformed findings are dropped (not silently — returned in `errors`).
    `file` is forced to `default_file` when provided. Confidence is clamped.
    """
    errors: List[str] = []
    clean: List[Dict[str, Any]] = []

    if isinstance(raw, list):  # tolerate a bare array
        raw = {"issues": raw}
    if not isinstance(raw, dict):
        return [], ["top-level output is not an object"]

    issues = raw.get("issues", [])
    if not isinstance(issues, list):
        return [], ["`issues` is not an array"]

    for idx, item in enumerate(issues):
        if not isinstance(item, dict):
            errors.append(f"issues[{idx}]: not an object")
            continue
        file = item.get("file") or default_file
        line = _coerce_line(item.get("line"))
        severity = str(item.get("severity", "")).lower()
        message = item.get("message")
        problems = []
        if not file or not isinstance(file, str):
            problems.append("missing file")
        if line is None:
            problems.append("missing/invalid line")
        if severity not in SEVERITIES:
            problems.append(f"invalid severity {item.get('severity')!r}")
        if not message or not isinstance(message, str):
            problems.append("missing message")
        if problems:
            errors.append(f"issues[{idx}]: {', '.join(problems)}")
            continue
        category = item.get("category")
        if category is not None and str(category).lower() not in CATEGORIES:
            errors.append(f"issues[{idx}]: unknown category {category!r}; nulled")
            category = None
        clean.append({
            "file": default_file or file,
            "line": line,
            "severity": severity,
            "message": message,
            "suggestion": _opt_str(item.get("suggestion")),
            "category": category.lower() if isinstance(category, str) else None,
            "end_line": _coerce_line(item.get("end_line")),
            "code_snippet": _opt_str(item.get("code_snippet")),
            "suggested_code": _opt_str(item.get("suggested_code")),
            "rule_id": _opt_str(item.get("rule_id")),
            "confidence": clamp_confidence(item.get("confidence", 0.5)),
        })

    return clean, errors


def _opt_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v)
    return s if s.strip() else None


def render_repair_message(errors: List[str], schema: Dict[str, Any] = REVIEW_OUTPUT_SCHEMA) -> str:
    """One-shot repair message appended on a failed first attempt."""
    import json
    err = "; ".join(errors) if errors else "output did not match schema"
    return (
        "Your previous output failed validation. "
        f"Problems: {err}. "
        "Respond again with JSON only, following the schema EXACTLY, no extra text.\n"
        f"Schema:\n{json.dumps(schema)}"
    )
