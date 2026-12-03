"""
Result Aggregator

Merges outputs from sub-agents into a unified SupervisorOutput.
Handles:
- Normalization of formats
- Deduplication of issues
- Summary generation
"""

import logging
from typing import Optional, List, Dict, Any

from ..schemas.common import (
    SupervisorOutput,
    AgentResult,
    AgentStatus,
    UserIntent,
    KBContext,
)
from ..schemas.parser_output import ParserOutput
from ..schemas.review_output import ReviewOutput, ReviewIssue, Severity
from ..schemas.test_output import TestOutput

logger = logging.getLogger(__name__)


class ResultAggregator:
    """
    Aggregates results from sub-agents into a unified output.
    
    Responsibilities:
    - Merge parser, review, and test outputs
    - Normalize formats
    - Remove duplicate issues
    - Generate final summary
    """
    
    def merge(
        self,
        parser_result: Optional[AgentResult] = None,
        review_result: Optional[AgentResult] = None,
        test_result: Optional[AgentResult] = None,
        kb_context: Optional[KBContext] = None,
        intent: Optional[UserIntent] = None,
    ) -> SupervisorOutput:
        """
        Merge results from all sub-agents.
        
        Args:
            parser_result: Result from Parser Agent
            review_result: Result from Code Review Agent
            test_result: Result from Unit Test Agent
            kb_context: Knowledge Base context used
            intent: Parsed user intent
            
        Returns:
            SupervisorOutput with aggregated results
        """
        output = SupervisorOutput()
        output.kb_context = kb_context
        output.intent = intent
        
        # Store individual results
        output.parser_result = parser_result
        output.review_result = review_result
        output.test_result = test_result
        
        # Extract outputs
        if parser_result and parser_result.status == AgentStatus.COMPLETED:
            output.parser_output = parser_result.output
        
        if review_result and review_result.status == AgentStatus.COMPLETED:
            output.review_output = review_result.output
        
        if test_result and test_result.status == AgentStatus.COMPLETED:
            output.test_output = test_result.output
        
        # Collect errors
        output.errors = self._collect_errors(parser_result, review_result, test_result)
        
        # Determine overall status
        output.status = self._determine_status(parser_result, review_result, test_result)
        
        # Post-process: deduplicate and enhance
        if output.review_output:
            # Phase E: confidence floor from env (REVIEW_CONFIDENCE_FLOOR / MIN_CONFIDENCE), default 0.5
            from ..env import env_float
            _floor = env_float(["REVIEW_CONFIDENCE_FLOOR", "MIN_CONFIDENCE"], 0.5)
            output.review_output = self._deduplicate_issues(output.review_output, confidence_floor=_floor)
            output.review_output = self._enrich_with_parser_data(
                output.review_output,
                output.parser_output
            )
            output.truncation_note = getattr(output.review_output, "truncation_note", None)

        # Server-derived, escalate-only risk tiering (OpenReviewer `risktier`)
        from ..precision import classify_risk_tier, requires_human_signoff
        changed_paths = _collect_changed_paths(output.parser_output, output.review_output)
        tier = classify_risk_tier(changed_paths)
        output.risk_tier = tier.value
        output.human_signoff_required = requires_human_signoff(tier)

        return output
    
    def _collect_errors(
        self,
        parser_result: Optional[AgentResult],
        review_result: Optional[AgentResult],
        test_result: Optional[AgentResult],
    ) -> List[str]:
        """Collect all errors from sub-agents."""
        errors = []
        
        for result in [parser_result, review_result, test_result]:
            if result and result.error:
                errors.append(f"{result.agent_name}: {result.error}")
        
        return errors
    
    def _determine_status(
        self,
        parser_result: Optional[AgentResult],
        review_result: Optional[AgentResult],
        test_result: Optional[AgentResult],
    ) -> AgentStatus:
        """Determine overall status based on sub-agent results."""
        results = [r for r in [parser_result, review_result, test_result] if r is not None]
        
        if not results:
            return AgentStatus.PENDING
        
        # If any critical agent failed, overall is failed
        # Parser is always critical
        if parser_result and parser_result.status == AgentStatus.FAILED:
            return AgentStatus.FAILED
        
        # If all completed, overall is completed
        if all(r.status == AgentStatus.COMPLETED for r in results):
            return AgentStatus.COMPLETED
        
        # If any running, overall is running
        if any(r.status == AgentStatus.RUNNING for r in results):
            return AgentStatus.RUNNING
        
        # Mixed results - partial completion
        if any(r.status == AgentStatus.COMPLETED for r in results):
            return AgentStatus.COMPLETED  # Partial success
        
        return AgentStatus.FAILED
    
    def _deduplicate_issues(
        self,
        review_output: ReviewOutput,
        confidence_floor: float = 0.5,
    ) -> ReviewOutput:
        """
        Remove duplicate issues from review output.

        Uses the shared precision engine: clamp confidence, apply a confidence
        floor (default 0.5; precision-first), dedupe on `file:line:category`
        keeping the strongest finding, apply a stable severity ordering.

        **No silent drops:** counts of dropped low-confidence / duplicate /
        truncated findings are recorded in `review_output.truncation_note`
        (rendered in `SupervisorOutput.truncation_note`), never silently lost.
        """
        if not review_output or not review_output.issues:
            return review_output

        from ..precision import filter_findings, render_truncation_note
        from ..schemas.review_output import Severity

        result = filter_findings(
            review_output.issues,
            severity_threshold=Severity.INFO,
            confidence_floor=confidence_floor,
            max_comments=None,
        )

        stats = result.stats
        note = render_truncation_note({
            "low-confidence dropped": stats.dropped_low_confidence,
            "below-severity dropped": stats.dropped_below_severity,
            "unanchorable": stats.dropped_unanchored,
            "duplicates merged": stats.dropped_duplicate,
            "over cap trimmed": stats.capped,
        })

        review_output.issues = result.findings
        review_output._recalculate_stats()
        review_output.truncation_note = note or None  # type: ignore[attr-defined]

        return review_output
    
    def _enrich_with_parser_data(
        self,
        review_output: ReviewOutput,
        parser_output: Optional[ParserOutput]
    ) -> ReviewOutput:
        """Enrich review issues with parser metadata."""
        if not review_output or not parser_output:
            return review_output
        
        # Add hotspot issues that weren't caught by review
        existing_locations = {(i.file, i.line) for i in review_output.issues}
        
        for hotspot in parser_output.hotspots:
            if (hotspot.file_path, hotspot.start_line) not in existing_locations:
                # Add hotspot as a review issue
                issue = ReviewIssue(
                    file=hotspot.file_path,
                    line=hotspot.start_line,
                    severity=Severity.MEDIUM if hotspot.severity == "warning" else Severity.HIGH,
                    message=hotspot.message,
                    suggestion="Consider refactoring to improve maintainability.",
                    rule_id=f"HOTSPOT_{hotspot.hotspot_type.upper()}",
                )
                review_output.issues.append(issue)
        
        review_output._recalculate_stats()
        return review_output
    
    def merge_incremental(
        self,
        existing_output: SupervisorOutput,
        new_result: AgentResult,
        agent_type: str,  # "parser", "review", "test"
    ) -> SupervisorOutput:
        """
        Incrementally merge a new result into existing output.
        
        Useful for streaming updates or checkpoint restoration.
        """
        if agent_type == "parser":
            existing_output.parser_result = new_result
            if new_result.status == AgentStatus.COMPLETED:
                existing_output.parser_output = new_result.output
        
        elif agent_type == "review":
            existing_output.review_result = new_result
            if new_result.status == AgentStatus.COMPLETED:
                existing_output.review_output = new_result.output
                if existing_output.parser_output:
                    existing_output.review_output = self._enrich_with_parser_data(
                        existing_output.review_output,
                        existing_output.parser_output
                    )
        
        elif agent_type == "test":
            existing_output.test_result = new_result
            if new_result.status == AgentStatus.COMPLETED:
                existing_output.test_output = new_result.output
        
        # Recalculate errors and status
        existing_output.errors = self._collect_errors(
            existing_output.parser_result,
            existing_output.review_result,
            existing_output.test_result,
        )
        existing_output.status = self._determine_status(
            existing_output.parser_result,
            existing_output.review_result,
            existing_output.test_result,
        )
        
        return existing_output


    async def merge_kb_filtered(
        self,
        parser_result: Optional[AgentResult] = None,
        review_result: Optional[AgentResult] = None,
        test_result: Optional[AgentResult] = None,
        kb_context: Optional[KBContext] = None,
        intent: Optional[UserIntent] = None,
        *,
        owner: str = "",
        repo: str = "",
        apply_kb: bool = True,
    ) -> SupervisorOutput:
        """
        `merge` + `apply_kb_filter`. Awaitable; for async callers (`_node_aggregate`).
        Fail-open on KB error.
        """
        output = self.merge(
            parser_result=parser_result,
            review_result=review_result,
            test_result=test_result,
            kb_context=kb_context,
            intent=intent,
        )
        if not apply_kb:
            return output
        try:
            from ..env import kb_enabled
            if kb_enabled(default=False) and output.review_output and getattr(output.review_output, "issues", None):
                from .kb_filter import apply_kb_filter
                filtered = await apply_kb_filter(output.review_output.issues, owner=owner, repo=repo)
                output.review_output.issues = filtered
                output.review_output._recalculate_stats()
                output.truncation_note = (output.truncation_note + "; " if output.truncation_note else "") + "KB filter applied"
        except Exception:
            pass  # fail-open
        return output


def _collect_changed_paths(parser_output, review_output) -> List[str]:
    """Gather changed file paths for server-derived risk tiering."""
    paths: List[str] = []
    files = getattr(parser_output, "files", None) or []
    for fm in files:
        p = getattr(fm, "path", None) or getattr(fm, "file_path", None)
        if p:
            paths.append(p)
    for issue in getattr(review_output, "issues", None) or []:
        if getattr(issue, "file", None):
            paths.append(issue.file)
    # de-dup, stable
    seen = set()
    out = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out
