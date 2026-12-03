"""
Token-budget chunking (ported from ai-code-reviewer `chunker.ts`).

`estimate_tokens` ~4 chars/token (not a real tokenizer). Greedy packing; a
single unit that exceeds budget is `too_large` (honest, not silently truncated).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from agent.precision import estimate_tokens

MIN_UNIT_BUDGET_TOKENS = 256


@dataclass
class Chunk:
    units: List[str] = field(default_factory=list)
    estimated_tokens: int = 0


@dataclass
class ChunkResult:
    chunks: List[Chunk] = field(default_factory=list)
    too_large: List[str] = field(default_factory=list)   # units that can't fit (honest)


def chunk_text(text: str, max_tokens: int, *, overlap_tokens: int = 0) -> List[str]:
    """Split text into ~max_tokens windows. Overlap repeated between windows."""
    if max_tokens < 1:
        max_tokens = MIN_UNIT_BUDGET_TOKENS
    if estimate_tokens(text) <= max_tokens:
        return [text]
    # work on ~4-char blocks
    block = max(1, max_tokens * 4)
    step = max(1, block - max(0, overlap_tokens) * 4)
    out: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        out.append(text[i:i + block])
        if i + block >= n:
            break
        i += step
    return out


def pack_units(units: Sequence[str], budget_tokens: int, *, overhead_tokens: int = 0) -> ChunkResult:
    """Greedily pack units into chunks within per-call token budget. Honest `too_large`."""
    budget = max(MIN_UNIT_BUDGET_TOKENS, budget_tokens - overhead_tokens)
    result = ChunkResult()
    current = Chunk()
    for unit in units:
        t = estimate_tokens(unit)
        if t > budget:
            result.too_large.append(unit)
            continue
        if current.estimated_tokens + t > budget and current.units:
            result.chunks.append(current)
            current = Chunk()
        current.units.append(unit)
        current.estimated_tokens += t
    if current.units:
        result.chunks.append(current)
    return result
