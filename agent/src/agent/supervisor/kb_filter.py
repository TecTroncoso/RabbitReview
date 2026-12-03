"""
KB Filter Module

Filters review suggestions using Knowledge Base learnings.
Removes or downgrades suggestions that conflict with past learnings
(e.g. suggestions previously rejected by users, known false positives).

Operates on :class:`agent.schemas.review_output.ReviewIssue` and reads
learnings through :class:`agent.services.kb_client.KBClient`.

Fail-open: if the KB is unavailable or returns nothing, all issues are kept.
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field, replace
import logging

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory
from agent.services.kb_client import KBClient


logger = logging.getLogger(__name__)


# false-positive indicators in free-text learnings
FP_INDICATORS = [
    "false positive",
    "not actually",
    "not a real",
    "incorrect detection",
    "wrongly flagged",
    "mistakenly identified",
    "false alarm",
]

# rejection indicators in free-text learnings
REJECTION_INDICATORS = [
    "[correction]",
    "[false_positive]",
    "user rejected",
    "not applicable",
    "unnecessary",
    "over-engineering",
    "acceptable pattern",
    "intentional",
]

CATEGORY_KEYWORDS: Dict[IssueCategory, List[str]] = {
    IssueCategory.SECURITY: ["security", "vulnerability", "injection", "xss"],
    IssueCategory.PERFORMANCE: ["performance", "slow", "optimization"],
    IssueCategory.STYLE: ["style", "formatting", "naming"],
    IssueCategory.COMPLEXITY: ["complexity", "complex", "cyclomatic"],
    IssueCategory.MAINTAINABILITY: ["maintainability", "readability", "refactor"],
    IssueCategory.BUG: ["bug", "logic error", "incorrect"],
}

SEVERITY_DOWNGRADE: Dict[Severity, Severity] = {
    Severity.CRITICAL: Severity.HIGH,
    Severity.HIGH: Severity.MEDIUM,
    Severity.MEDIUM: Severity.LOW,
    Severity.LOW: Severity.INFO,
    Severity.INFO: Severity.INFO,
}


@dataclass
class FilteredIssue:
    """An issue that was filtered out or modified."""
    issue: ReviewIssue
    reason: str
    learning_id: Optional[str] = None
    confidence: float = 0.0


@dataclass
class FilterResult:
    """Result of KB filtering."""
    kept: List[ReviewIssue] = field(default_factory=list)
    removed: List[FilteredIssue] = field(default_factory=list)
    modifications: int = 0


def _learning_text(learning: Dict[str, Any]) -> str:
    return str(
        learning.get("content")
        or learning.get("learning")
        or learning.get("learning_text")
        or ""
    )


def _learning_score(learning: Dict[str, Any]) -> float:
    raw = learning.get("relevance_score", learning.get("score", learning.get("confidence", 0.5)))
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.5


def _learning_id(learning: Dict[str, Any]) -> Optional[str]:
    value = learning.get("id", learning.get("learning_id"))
    return str(value) if value is not None else None


class KBFilter:
    """
    Filters review issues using Knowledge Base learnings.

    Strategies:
    1. False-positive learnings: issues matching known false positives are removed
    2. Rejection learnings: issues matching previously rejected suggestions are removed
    3. Moderate-similarity rejection: issue severity is downgraded one level
    """

    def __init__(
        self,
        kb_client: Optional[KBClient] = None,
        confidence_threshold: float = 0.7,
        similarity_threshold: float = 0.8,
        enable_downgrade: bool = True,
        max_learnings: int = 20,
    ):
        self.kb_client = kb_client
        self.confidence_threshold = confidence_threshold
        self.similarity_threshold = similarity_threshold
        self.enable_downgrade = enable_downgrade
        self.max_learnings = max_learnings
        self._learnings_cache: Dict[str, List[Dict[str, Any]]] = {}

    def _get_client(self) -> Optional[KBClient]:
        if self.kb_client is not None:
            return self.kb_client
        try:
            return KBClient()
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Could not create KB client: %s", e)
            return None

    async def filter(
        self,
        issues: List[ReviewIssue],
        owner: str,
        repo: str,
    ) -> FilterResult:
        """Filter issues using KB learnings. Fail-open on any KB error."""
        if not issues:
            return FilterResult(kept=[], removed=[], modifications=0)

        client = self._get_client()
        if client is None:
            logger.info("KB not available, skipping filter")
            return FilterResult(kept=list(issues), removed=[], modifications=0)

        learnings = await self._get_learnings(client, owner, repo, issues)
        if not learnings:
            logger.info("No relevant learnings found, keeping all issues")
            return FilterResult(kept=list(issues), removed=[], modifications=0)

        logger.info("Found %d relevant learnings for filtering", len(learnings))

        kept: List[ReviewIssue] = []
        removed: List[FilteredIssue] = []
        modifications = 0

        for issue in issues:
            verdict = self._should_filter(issue, learnings)
            if verdict is None:
                kept.append(issue)
            elif verdict.reason == "downgrade":
                kept.append(self._downgrade_issue(issue))
                modifications += 1
            else:
                removed.append(verdict)

        logger.info(
            "Filter result: %d kept, %d removed, %d modified",
            len(kept), len(removed), modifications,
        )
        return FilterResult(kept=kept, removed=removed, modifications=modifications)

    async def _get_learnings(
        self,
        client: KBClient,
        owner: str,
        repo: str,
        issues: List[ReviewIssue],
    ) -> List[Dict[str, Any]]:
        cache_key = f"{owner}/{repo}"
        if cache_key in self._learnings_cache:
            return self._learnings_cache[cache_key]

        file_paths = sorted({i.file for i in issues})
        pr_context = f"{owner}/{repo}"
        try:
            context = await client.query_context(
                file_paths=file_paths,
                pr_context=pr_context,
                max_learnings=self.max_learnings,
                repo=_repo_filter(owner, repo),
            )
            learnings = list(context.learnings or [])
            self._learnings_cache[cache_key] = learnings
            return learnings
        except Exception as e:
            logger.error("Failed to get learnings: %s", e)
            return []

    def _should_filter(
        self,
        issue: ReviewIssue,
        learnings: List[Dict[str, Any]],
    ) -> Optional[FilteredIssue]:
        for learning in learnings:
            text = _learning_text(learning)
            if not text:
                continue
            score = _learning_score(learning)
            learning_id = _learning_id(learning)

            if self._is_false_positive_learning(text, issue) and score >= self.confidence_threshold:
                return FilteredIssue(
                    issue=issue,
                    reason=f"Known false positive: {text[:100]}",
                    learning_id=learning_id,
                    confidence=score,
                )

            if self._is_rejected_suggestion(text, issue):
                if score >= self.similarity_threshold:
                    return FilteredIssue(
                        issue=issue,
                        reason=f"Previously rejected: {text[:100]}",
                        learning_id=learning_id,
                        confidence=score,
                    )
                if score >= self.confidence_threshold and self.enable_downgrade:
                    return FilteredIssue(
                        issue=issue,
                        reason="downgrade",
                        learning_id=learning_id,
                        confidence=score,
                    )
        return None

    def _is_false_positive_learning(self, learning_text: str, issue: ReviewIssue) -> bool:
        learning_lower = learning_text.lower()
        if not any(ind in learning_lower for ind in FP_INDICATORS):
            return False
        keywords = CATEGORY_KEYWORDS.get(issue.category, [issue.category.value if issue.category else ""])
        return any(kw and kw in learning_lower for kw in keywords)

    def _is_rejected_suggestion(self, learning_text: str, issue: ReviewIssue) -> bool:
        learning_lower = learning_text.lower()
        if not any(ind in learning_lower for ind in REJECTION_INDICATORS):
            return False

        file_name = issue.file.split("/")[-1]
        if file_name.lower() in learning_lower:
            return True

        issue_words = set(issue.message.lower().split())
        learning_words = set(learning_lower.split())
        overlap = len(issue_words & learning_words)
        return overlap >= 3

    def _downgrade_issue(self, issue: ReviewIssue) -> ReviewIssue:
        new_severity = SEVERITY_DOWNGRADE.get(issue.severity, issue.severity)
        note = issue.message
        if new_severity != issue.severity:
            note += "\n\n_Note: Severity downgraded based on past learnings._"
        return replace(
            issue,
            severity=new_severity,
            message=note,
            confidence=issue.confidence * 0.9,
        )


async def filter_with_kb(
    issues: List[ReviewIssue],
    owner: str,
    repo: str,
    **kwargs,
) -> FilterResult:
    """Convenience function to filter issues with KB."""
    kb_filter = KBFilter(**kwargs)
    return await kb_filter.filter(issues, owner, repo)

async def apply_kb_filter(
    issues,
    owner: str,
    repo: str,
    kb_client=None,
    **kwargs,
):
    """Convenience async entrypoint: apply KBFilter and return kept issues (fail-open)."""
    return (await KBFilter(kb_client=kb_client, **kwargs).filter(issues, owner, repo)).kept


def _repo_filter(owner: str, repo: str) -> Optional[str]:
    """owner/repo for KB repo filter; extract `o/r` from a repo URL if possible."""
    o = (owner or "").strip()
    r = (repo or "").strip()
    if o and r and o != r:
        return f"{o}/{r}"
    # derive from a URL/path like https://github.com/o/r or o/r
    cand = r or o
    if not cand:
        return None
    cand = cand.rstrip("/").removesuffix(".git")
    parts = [p for p in cand.replace("\\", "/").split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return cand or None
