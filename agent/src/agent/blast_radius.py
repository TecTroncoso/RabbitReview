"""
Blast-radius context (ported from OpenReviewer `context.ts`).

Given changed files + parsed structure, find which changed symbols are referenced
(called) by code OUTSIDE the changed files. Pure; no I/O. Uses the semantic
call graph produced by `agent.parsers` (`ParserOutput.call_graph` / `symbols`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set


def _norm(path: str) -> str:
    return (path or "").replace("\\", "/").lstrip("./")


@dataclass
class BlastRadius:
    """Who depends on what changed."""
    changed_files: List[str] = field(default_factory=list)
    changed_symbols: List[str] = field(default_factory=list)
    # callers in unchanged files that call changed symbols
    external_callers: List[Dict[str, str]] = field(default_factory=list)
    # symbol -> list of caller "file" locations
    symbol_dependents: Dict[str, List[str]] = field(default_factory=dict)

    def to_prompt_context(self, max_items: int = 40) -> str:
        if not self.external_callers:
            return "No external callers detected for changed symbols."
        lines = ["**Blast radius — changed symbols referenced outside the diff:**"]
        for c in self.external_callers[:max_items]:
            lines.append(f"- `{c['caller']}` ({c['caller_file']}:{c['caller_line']}) calls `{c['callee']}`")
        if len(self.external_callers) > max_items:
            lines.append(f"- … +{len(self.external_callers) - max_items} more")
        return "\n".join(lines)


def _symbol_name(symbol) -> Optional[str]:
    return getattr(symbol, "name", None)


def _symbol_file(symbol) -> str:
    return _norm(getattr(symbol, "file_path", None) or getattr(symbol, "file", "") or "")


def compute_blast_radius(parser_output, changed_files: Sequence[str]) -> BlastRadius:
    """Compute blast radius from a `ParserOutput` (duck-typed)."""
    changed = {_norm(f) for f in changed_files}
    br = BlastRadius(changed_files=sorted(changed))

    symbols = getattr(parser_output, "symbols", None) or []
    changed_symbols: Set[str] = set()
    for sym in symbols:
        if _symbol_file(sym) in changed:
            name = _symbol_name(sym)
            if name:
                changed_symbols.add(name)
    br.changed_symbols = sorted(changed_symbols)

    call_graph = getattr(parser_output, "call_graph", None) or []
    dependents: Dict[str, List[str]] = {}
    for entry in call_graph:
        caller_file = _norm(getattr(entry, "caller_file", "") or "")
        caller = getattr(entry, "caller", "") or caller_file
        caller_line = getattr(entry, "caller_line", 0) or 0
        callees = getattr(entry, "callees", None) or []
        if caller_file in changed:
            continue  # only external callers
        for callee in callees:
            short = callee.split(".")[-1]
            target = callee if callee in changed_symbols else (short if short in changed_symbols else None)
            if target:
                loc = f"{caller_file}:{caller_line}"
                br.external_callers.append({
                    "caller": caller,
                    "caller_file": caller_file,
                    "caller_line": str(caller_line),
                    "callee": target,
                })
                dependents.setdefault(target, []).append(loc)

    br.symbol_dependents = dependents
    return br
