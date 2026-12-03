"""
Bounded concurrency (ported from ai-code-reviewer `mapWithConcurrency` +
OpenReviewer `mapWithConcurrency`).

Order-preserving worker pool; a shared cursor; never exceeds `limit`.
"""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable, List, Sequence, TypeVar


T = TypeVar("T")
R = TypeVar("R")


async def map_with_concurrency(
    items: Sequence[T],
    limit: int,
    fn: Callable[[T], Awaitable[R]],
) -> List[R]:
    """Run `fn` over `items` with at most `limit` concurrent tasks; preserve order."""
    total = len(items)
    if total == 0:
        return []
    n = max(1, min(int(limit), total))
    results: List[R] = [None] * total  # type: ignore[list-item]
    cursor = 0
    lock = asyncio.Lock()

    async def worker() -> None:
        nonlocal cursor
        while True:
            async with lock:
                i = cursor
                cursor += 1
            if i >= total:
                return
            results[i] = await fn(items[i])

    await asyncio.gather(*(worker() for _ in range(n)))
    return results
