"""
Reducer Module

Merges and deduplicates review issues from multiple sources (Parser, Review agents).

Handles:
- Deduplication of similar issues
- Priority-based merging
- Consolidation of overlapping line ranges
- Honest caps (per-file and global), with stable ordering

Operates on :class:`agent.schemas.review_output.ReviewIssue`.
"""

from typing import List, Dict, Optional
from dataclasses import dataclass, replace
import logging

from agent.schemas.review_output import ReviewIssue, Severity, IssueCategory


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssueKey:
    """Key for identifying similar issues."""
    file: str
    line_bucket: int
    category: Optional[IssueCategory]

    def __hash__(self) -> int:
        return hash((self.file, self.line_bucket, self.category))

    def __eq__(self, other) -> bool:
        if not isinstance(other, IssueKey):
            return False
        return (
            self.file == other.file
            and self.line_bucket == other.line_bucket
            and self.category == other.category
        )


class Reducer:
    """
    Reduces and merges review issues from multiple agents.

    Strategies:
    1. Exact deduplication: remove identical issues
    2. Similar deduplication: merge on same location with same category
    3. Priority merging: keep highest severity when merging
    4. Confidence boosting: increase confidence when multiple sources agree
    5. Honest caps: per-file and global limits, severity/confidence first
    """

    # Severity ranking (higher = more severe)
    SEVERITY_RANK = {
        Severity.CRITICAL: 5,
        Severity.HIGH: 4,
        Severity.MEDIUM: 3,
        Severity.LOW: 2,
        Severity.INFO: 1,
    }

    def __init__(
        self,
        line_proximity_threshold: int = 3,
        confidence_boost: float = 0.1,
        max_issues_per_file: int = 20,
        max_total_issues: int = 50,
    ):
        """
        Initialize reducer.

        Args:
            line_proximity_threshold: Lines within this range are considered "same location"
            confidence_boost: Boost applied when multiple sources find same issue
            max_issues_per_file: Maximum issues to keep per file
            max_total_issues: Maximum total issues to return
        """
        self.line_proximity_threshold = max(1, line_proximity_threshold)
        self.confidence_boost = confidence_boost
        self.max_issues_per_file = max_issues_per_file
        self.max_total_issues = max_total_issues

    def reduce(
        self,
        parser_issues: List[ReviewIssue],
        review_issues: List[ReviewIssue],
    ) -> List[ReviewIssue]:
        """
        Reduce issues from parser and review agents.

        Args:
            parser_issues: Issues from Parser Agent (static analysis)
            review_issues: Issues from Review Agent (LLM review)

        Returns:
            Deduplicated, merged, capped, sorted list of issues.
        """
        all_issues = list(parser_issues) + list(review_issues)

        if not all_issues:
            return []

        logger.info(
            "Reducing %d issues (%d parser, %d review)",
            len(all_issues), len(parser_issues), len(review_issues),
        )

        # Step 1: group by file
        by_file: Dict[str, List[ReviewIssue]] = {}
        for issue in all_issues:
            by_file.setdefault(issue.file, []).append(issue)

        # Step 2: deduplicate within each file; honest per-file cap
        reduced_issues: List[ReviewIssue] = []
        for file_issues in by_file.values():
            file_reduced = self._deduplicate_file_issues(file_issues)
            if len(file_reduced) > self.max_issues_per_file:
                file_reduced = self._prioritize_issues(file_reduced, self.max_issues_per_file)
            reduced_issues.extend(file_reduced)

        # Step 3: honest global cap
        if len(reduced_issues) > self.max_total_issues:
            reduced_issues = self._prioritize_issues(reduced_issues, self.max_total_issues)

        # Step 4: stable ordering — severity desc, confidence desc, file, line
        reduced_issues.sort(
            key=lambda i: (
                -self.SEVERITY_RANK.get(i.severity, 0),
                -i.confidence,
                i.file,
                i.line,
            )
        )

        logger.info("Reduced to %d issues", len(reduced_issues))
        return reduced_issues

    def _deduplicate_file_issues(self, issues: List[ReviewIssue]) -> List[ReviewIssue]:
        """Deduplicate issues within a single file."""
        if not issues:
            return []

        groups: Dict[IssueKey, List[ReviewIssue]] = {}
        for issue in issues:
            key = IssueKey(
                file=issue.file,
                line_bucket=self._normalize_line(issue.line),
                category=issue.category,
            )
            groups.setdefault(key, []).append(issue)

        merged: List[ReviewIssue] = []
        for group in groups.values():
            if len(group) == 1:
                merged.append(group[0])
            else:
                merged.append(self._merge_issues(group))
        return merged

    def _normalize_line(self, line: int) -> int:
        """Normalize line number to bucket for grouping."""
        try:
            line = int(line)
        except (TypeError, ValueError):
            line = 0
        return (max(0, line) // self.line_proximity_threshold) * self.line_proximity_threshold

    def _merge_issues(self, issues: List[ReviewIssue]) -> ReviewIssue:
        """Merge multiple similar issues into one."""
        if len(issues) == 1:
            return issues[0]

        # highest severity first, then confidence
        sorted_issues = sorted(
            issues,
            key=lambda i: (self.SEVERITY_RANK.get(i.severity, 0), i.confidence),
            reverse=True,
        )
        base = sorted_issues[0]

        # boost confidence when independent sources agree
        boosted_confidence = min(1.0, base.confidence + self.confidence_boost)

        # combine distinct messages
        messages = list(dict.fromkeys(i.message for i in issues))
        if len(messages) > 1:
            other_messages = [m for m in messages if m != base.message]
            combined_message = base.message
            if other_messages:
                combined_message += f"\n\nAdditional context: {other_messages[0][:200]}"
        else:
            combined_message = base.message

        # first available suggestion / suggested code wins
        combined_suggestion = next((i.suggestion for i in issues if i.suggestion), None)
        combined_suggested_code = next((i.suggested_code for i in issues if i.suggested_code), None)

        # smallest line span that covers the group
        starts = [i.line for i in issues]
        ends = [i.end_line if i.end_line is not None else i.line for i in issues]
        merged_line = min(starts) if starts else base.line
        merged_end = max(ends) if ends else base.end_line

        return replace(
            base,
            line=merged_line,
            end_line=merged_end,
            message=combined_message,
            suggestion=combined_suggestion,
            suggested_code=combined_suggested_code,
            confidence=boosted_confidence,
        )

    def _prioritize_issues(self, issues: List[ReviewIssue], limit: int) -> List[ReviewIssue]:
        """Select top issues by priority: severity desc, confidence desc, line asc."""
        sorted_issues = sorted(
            issues,
            key=lambda i: (
                -self.SEVERITY_RANK.get(i.severity, 0),
                -i.confidence,
                i.line,
            ),
        )
        return sorted_issues[:limit]


def reduce_issues(
    parser_issues: List[ReviewIssue],
    review_issues: List[ReviewIssue],
    **kwargs,
) -> List[ReviewIssue]:
    """Convenience function to reduce issues."""
    reducer = Reducer(**kwargs)
    return reducer.reduce(parser_issues, review_issues)
