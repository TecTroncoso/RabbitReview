"""
Path filtering (ported from ai-code-reviewer `glob-filter.ts` + OpenReviewer `filters.ts`).

Order: exclude -> include -> skip deleted -> skip binary -> `max_files`.
Default excludes skip lockfiles, build output, minified, snapshots.
Globs via `fnmatch` (with `**` support translated to `.*`). No silent drops:
every skipped file is returned with a `SkipReason`.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, List, Optional, Sequence, Tuple


class SkipReason(str, Enum):
    EXCLUDED = "excluded"
    NOT_INCLUDED = "not_included"
    DELETED = "deleted"
    BINARY = "binary"
    MAX_FILES = "max_files"


DEFAULT_EXCLUDES: List[str] = [
    "**/*.lock", "**/package-lock.json", "**/pnpm-lock.yaml", "**/yarn.lock",
    "**/poetry.lock", "**/Cargo.lock", "**/uv.lock", "**/bun.lockb", "**/bun.lock",
    "**/dist/**", "dist/**", "**/build/**", "**/node_modules/**", "**/.next/**",
    "**/*.min.*", "**/__snapshots__/**", "**/*.snap",
    "**/*.map", "**/*.pyc", "**/*.so", "**/*.dll", "**/*.exe",
]


def _glob_to_regex(pattern: str) -> "re.Pattern[str]":
    # translate `**/` and `**` to match any number of path segments
    p = pattern.replace("\\", "/")
    out = []
    i = 0
    while i < len(p):
        c = p[i]
        if p.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif p.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def _match_any(path: str, patterns: Sequence[str]) -> bool:
    norm = path.replace("\\", "/").lstrip("./")
    base = norm.split("/")[-1]
    for pat in patterns:
        rx = _glob_to_regex(pat)
        if rx.match(norm) or rx.match(base) or fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(base, pat):
            return True
    return False


@dataclass
class Partition:
    review: List[object] = field(default_factory=list)
    skipped: List[Tuple[object, SkipReason]] = field(default_factory=list)


def partition_files(
    files: Sequence[object],
    *,
    include: Sequence[str] = (),
    exclude: Sequence[str] = (),
    max_files: Optional[int] = None,
    default_excludes: bool = True,
    path_of: Callable[[object], str] = lambda f: getattr(f, "path", None) or getattr(f, "file_path", "") or "",
    is_deleted: Callable[[object], bool] = lambda f: bool(getattr(f, "is_deleted", False) or getattr(f, "deleted", False)),
    is_binary: Callable[[object], bool] = lambda f: bool(getattr(f, "is_binary", False) or getattr(f, "binary", False)),
) -> Partition:
    """Split files into review / skipped(with reason). No silent truncation."""
    excl = list(exclude) + (DEFAULT_EXCLUDES if default_excludes else [])
    inc = list(include)
    result = Partition()
    reviewable: List[object] = []

    for f in files:
        path = path_of(f) or ""
        if _match_any(path, excl):
            result.skipped.append((f, SkipReason.EXCLUDED))
            continue
        if inc and not _match_any(path, inc):
            result.skipped.append((f, SkipReason.NOT_INCLUDED))
            continue
        if is_deleted(f):
            result.skipped.append((f, SkipReason.DELETED))
            continue
        if is_binary(f):
            result.skipped.append((f, SkipReason.BINARY))
            continue
        reviewable.append(f)

    if max_files is not None and len(reviewable) > max_files:
        overflow = reviewable[max_files:]
        reviewable = reviewable[:max_files]
        for f in overflow:
            result.skipped.append((f, SkipReason.MAX_FILES))

    result.review = reviewable
    return result
