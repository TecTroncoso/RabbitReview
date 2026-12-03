"""Elasticsearch utilities for the knowledge base."""

from .hybrid_search import init_index, hybrid_search, build_hybrid_search_body

__all__ = ["init_index", "hybrid_search", "build_hybrid_search_body"]
