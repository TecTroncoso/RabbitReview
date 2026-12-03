"""
Checkpointing (Phase 5).

`MemorySaver` (current supervisor) loses state on restart. This provides a
pluggable `CheckpointStore` protocol + in-memory + JSON-file implementations.
`AgentCheckpoint` (SQLAlchemy) + `enable_checkpointing` can back a DB store.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol


@dataclass
class Checkpoint:
    session_id: str
    checkpoint_id: str
    state: Dict[str, Any]
    timestamp: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class CheckpointStore(Protocol):
    def save(self, checkpoint: Checkpoint) -> None: ...
    def load(self, session_id: str, checkpoint_id: str) -> Optional[Checkpoint]: ...
    def list(self, session_id: str) -> List[Checkpoint]: ...
    def delete(self, session_id: str) -> None: ...


class InMemoryCheckpointStore:
    def __init__(self) -> None:
        self._data: Dict[str, Dict[str, Checkpoint]] = {}

    def save(self, checkpoint: Checkpoint) -> None:
        self._data.setdefault(checkpoint.session_id, {})[checkpoint.checkpoint_id] = checkpoint

    def load(self, session_id: str, checkpoint_id: str) -> Optional[Checkpoint]:
        return self._data.get(session_id, {}).get(checkpoint_id)

    def list(self, session_id: str) -> List[Checkpoint]:
        return list(self._data.get(session_id, {}).values())

    def delete(self, session_id: str) -> None:
        self._data.pop(session_id, None)


class JsonFileCheckpointStore:
    """Atomic JSON-file checkpointing (survives restart; not a full DB)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _file(self, session_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)
        return self.root / f"{safe}.json"

    def _read(self, session_id: str) -> Dict[str, Any]:
        f = self._file(session_id)
        if not f.exists():
            return {}
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return {}  # corrupt -> fresh

    def save(self, checkpoint: Checkpoint) -> None:
        data = self._read(checkpoint.session_id)
        data[checkpoint.checkpoint_id] = {
            "session_id": checkpoint.session_id,
            "checkpoint_id": checkpoint.checkpoint_id,
            "state": checkpoint.state,
            "timestamp": checkpoint.timestamp,
            "metadata": checkpoint.metadata,
        }
        target = self._file(checkpoint.session_id)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(target)  # atomic

    def load(self, session_id: str, checkpoint_id: str) -> Optional[Checkpoint]:
        entry = self._read(session_id).get(checkpoint_id)
        return _to_checkpoint(entry) if entry else None

    def list(self, session_id: str) -> List[Checkpoint]:
        return [_to_checkpoint(e) for e in self._read(session_id).values()]

    def delete(self, session_id: str) -> None:
        f = self._file(session_id)
        if f.exists():
            f.unlink()


def _to_checkpoint(entry: Dict[str, Any]) -> Checkpoint:
    return Checkpoint(
        session_id=entry.get("session_id", ""),
        checkpoint_id=entry.get("checkpoint_id", ""),
        state=entry.get("state", {}),
        timestamp=entry.get("timestamp"),
        metadata=entry.get("metadata", {}),
    )
