"""
Dedicated security pass (ported from OpenReviewer).

A focused second review concentrated on security, run in parallel with the
general correctness review. Enumerated threat classes, explicit exclusions,
mandatory exploit scenario, check-mitigation-first, 0.8-style floor, injection
guard. Security-only prompt; never downgrades/auth-spoofs; server derives risk.

Pure helpers here; the actual LLM call is injected by the caller.
"""

from __future__ import annotations

from typing import Iterable, List

from agent.schemas.review_output import ReviewIssue, IssueCategory
from agent.precision import clamp_confidence, dedupe_keep_strongest, sort_findings, INJECTION_GUARD


SECURITY_CATEGORIES = [
    "injection (SQL / command / template / header / log)",
    "broken authentication & session handling",
    "broken access control / privilege escalation / IDOR / tenant isolation",
    "sensitive data exposure / secrets / PII in logs or responses",
    "cryptographic misuse / weak hashing / predictable randomness / TLS",
    "SSRF / CSRF / open redirect",
    "unsafe deserialization / eval / code execution",
    "path traversal / arbitrary file read-write",
    "XSS / unsafe rendering / DOM sinks",
    "insecure dependency versions / known-CVE usage",
    "misconfiguration / insecure defaults / CORS / CSP",
    "race conditions / TOCTOU in security-relevant paths",
    "webhook signature verification / replay",
    "mass assignment / unbounded input / DoS",
]

SECURITY_EXCLUSIONS = [
    "not a concrete, exploitable issue with a demonstrated path",
    "style / naming / formatting / non-security maintainability",
    "issues defined-elsewhere or already mitigated in code",
    "theoretical issues with no realistic attacker path",
    "anything not anchored to a real changed line",
]

SECURITY_REVIEW_SYSTEM_PROMPT = f"""You are a senior application-security reviewer.
Review ONLY for security. A finding must include a concrete exploit scenario and
a precise `file:line` receipt. Check whether mitigations already exist BEFORE
flagging. Default to NOT flagging when unsure. Confidence honesty; floor 0.8.

{INJECTION_GUARD}

THREAT CLASSES to look for:
{chr(10).join('- ' + c for c in SECURITY_CATEGORIES)}

EXCLUDE (do not report):
{chr(10).join('- ' + e for e in SECURITY_EXCLUSIONS)}

Mark every finding `category: "security"`. Respond JSON only:
{{"issues": [{{"file","line","severity","message","suggestion","category":"security","confidence", "code_snippet"}}]}}.
Empty array when nothing qualifies."""


def mark_security(issues: Iterable[ReviewIssue]) -> List[ReviewIssue]:
    """Force category=security and clamp confidence for security-pass output."""
    out: List[ReviewIssue] = []
    for i in issues:
        out.append(_replace(i, category=IssueCategory.SECURITY, confidence=clamp_confidence(i.confidence)))
    return out


def _replace(issue: ReviewIssue, **kw) -> ReviewIssue:
    from dataclasses import replace
    return replace(issue, **kw)


def merge_findings(general: List[ReviewIssue], security: List[ReviewIssue], confidence_floor: float = 0.0) -> List[ReviewIssue]:
    """
    Merge general + security findings: force security category on security set,
    clamp, drop below floor, dedupe `file:line:category` keep-strongest, sort.
    """
    combined = list(general) + mark_security(security)
    combined = [i for i in combined if clamp_confidence(i.confidence) >= confidence_floor]
    return sort_findings(dedupe_keep_strongest(combined))
