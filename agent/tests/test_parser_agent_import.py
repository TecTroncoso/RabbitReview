"""Regression test: ParserAgent must import AnalysisPipeline from agent.parsers (Phase 0 fix)."""

from agent.parsers.pipeline import AnalysisPipeline
from agent.parsers import AnalysisPipeline as ReexportedPipeline
from agent.subagents.parser_agent import ParserAgent


def test_analysis_pipeline_importable():
    assert AnalysisPipeline is ReexportedPipeline
    assert AnalysisPipeline() is not None


def test_parser_agent_pipeline_loads():
    agent = ParserAgent()
    pipeline = agent._get_pipeline()
    assert isinstance(pipeline, AnalysisPipeline)
