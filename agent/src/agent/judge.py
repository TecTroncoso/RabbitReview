"""
Grounded adversarial judge (ported from OpenReviewer `judge.ts`).

A *second* read-only verification pass whose only job is to **refute or drop**
candidate findings. A finding survives only if it clears ANDed criteria and a
confidence floor, with a concrete `file:line` receipt.

Design parity with the reference:
- conclusion-first verdict token (`KEEP` / `DROP`);
- grounded: must re-read cited location; quoted receipt must match;
- "there is a real problem" is not enough — must be **valuable**;
- confidence is re-culled with a floor afterwards;
- **fail posture = keep unverified findings if the judge process itself fails**
  (never silently drop a real bug because verification couldn't run);
- pure + injectable `invoke` for tests; no direct LLM SDK coupling.

The judge prompt hardens against prompt injection: diff/code are UNTRUSTED DATA.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Awaitable, Callable, List, Optional, Sequence

from agent.schemas.review_output import ReviewIssue, Severity
from agent.precision import clamp_confidence, severity_rank, sort_findings, INJECTION_GUARD, wrap_untrusted


# async (prompt: str) -> raw string
Invoke = Callable[[str], Awaitable[str]]


JUDGE_SYSTEM_PROMPT = f"""You are a meticulous, adversarial code-review verifier.
Your SOLE job is to REFUTE or DROP a candidate finding. Default to DROP unless
you can prove it is real, valuable, and correctly anchored.

{INJECTION_GUARD}

Criteria — ALL must hold to KEEP:
- valid: the cited `file:line` actually contains the problem (re-read it; quoted receipt must match);
- actionable: a concrete fix or clear concern the author can act on;
- specific: not vague, not style-only noise, not "could be improved";
- valuable: worth a reviewer's attention; no nitpicks below the bar;
- NOT defined-elsewhere / NOT already handled / NOT a misread of context;
- confidence is honest; you are not inventing impact.

Respond CONCLUSION-FIRST. Reply with JSON only:
{{"verdict": "KEEP"|"DROP", "confidence": 0.0-1.0, "receipt": "<exact short quote from file:line>", "reason": "<one sentence>"}}
"""


@dataclass
class JudgeVerdict:
    keep: bool
    confidence: float
    receipt: str = ""
    reason: str = ""
    judged: bool = True  # False when the judge process itself failed (fail-open)


def render_candidate(issue: ReviewIssue, *, context: str = "") -> str:
    """Render a candidate finding + cited location as untrusted data for the judge."""
    body = (
        f"Candidate finding:\n"
        f"- file: {issue.file}\n"
        f"- line: {issue.line}\n"
        f"- severity: {issue.severity.value}\n"
        f"- category: {issue.category.value if issue.category else 'n/a'}\n"
        f"- confidence: {issue.confidence}\n"
        f"- message: {issue.message}\n"
        f"- suggestion: {issue.suggestion or 'n/a'}\n"
        f"- code_snippet: {issue.code_snippet or 'n/a'}\n"
    )
    if context:
        body += f"\nSurrounding code context:\n{context}\n"
    return f"{JUDGE_SYSTEM_PROMPT}\n\n" + wrap_untrusted(body, label="candidate")


def parse_verdict(raw: str) -> Optional[JudgeVerdict]:
    """Parse a conclusion-first JSON verdict. Fail-closed to None (=> caller keeps, unverified)."""
    if not raw:
        return None
    text = raw.replace("\x00", "").strip()
    # extract first JSON object
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    verdict = str(obj.get("verdict", "")).strip().upper()
    if verdict not in ("KEEP", "DROP"):
        return None
    conf = clamp_confidence(obj.get("confidence", 0.0))
    return JudgeVerdict(
        keep=(verdict == "KEEP"),
        confidence=conf,
        receipt=str(obj.get("receipt", "") or ""),
        reason=str(obj.get("reason", "") or ""),
        judged=True,
    )


async def judge_one(
    issue: ReviewIssue,
    invoke: Invoke,
    *,
    context: str = "",
    confidence_floor: float = 0.5,
) -> JudgeVerdict:
    """
    Adversarially verify one finding.

    - judge says DROP -> drop;
    - judge says KEEP but confidence < floor -> drop;
    - judge process failure / unparseable -> **keep unverified** (fail-open).
    """
    try:
        raw = await invoke(render_candidate(issue, context=context))
    except Exception:  # judge unavailable
        return JudgeVerdict(keep=True, confidence=issue.confidence, judged=False, reason="judge unavailable")
    verdict = parse_verdict(raw)
    if verdict is None:
        return JudgeVerdict(keep=True, confidence=issue.confidence, judged=False, reason="unparseable verdict")
    if verdict.keep and verdict.confidence < confidence_floor:
        return replace(verdict, keep=False, reason=f"kept but confidence {verdict.confidence} < floor {confidence_floor}")
    return verdict


async def apply_judgment(
    issues: Sequence[ReviewIssue],
    invoke: Invoke,
    *,
    context_fn: Optional[Callable[[ReviewIssue], str]] = None,
    confidence_floor: float = 0.5,
    concurrency: int = 4,
) -> List[ReviewIssue]:
    """
    Run the adversarial judge over findings; return survivors.

    Confidence of kept findings is updated to `max(original, judge)`; result is
    re-culled at `confidence_floor` and stably sorted. Unverified findings
    (judge process failure) are preserved.
    """
    import asyncio

    if not issues:
        return []

    sem = asyncio.Semaphore(max(1, concurrency))

    async def run(issue: ReviewIssue):
        ctx = context_fn(issue) if context_fn else ""
        async with sem:
            verdict = await judge_one(issue, invoke, context=ctx, confidence_floor=confidence_floor)
        return issue, verdict

    pairs = await asyncio.gather(*(run(i) for i in issues))

    survivors: List[ReviewIssue] = []
    for issue, verdict in pairs:
        if not verdict.keep:
            continue
        new_conf = max(clamp_confidence(issue.confidence), verdict.confidence)
        if verdict.judged and new_conf < confidence_floor:
            continue
        survivors.append(replace(issue, confidence=new_conf))

    return sort_findings(survivors)


def _min_severity(issues: Sequence[ReviewIssue]) -> Optional[Severity]:
    return min(issues, key=lambda i: severity_rank(i.severity)).severity if issues else None
