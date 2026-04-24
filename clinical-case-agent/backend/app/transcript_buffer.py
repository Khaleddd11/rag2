from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Deque, Dict, List, Literal, Tuple

Role = Literal["user", "assistant"]


def _clip(text: str, limit: int) -> str:
    compact = " ".join(text.strip().split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


@dataclass
class _SessionSlice:
    rolling_note: str = ""
    turns: Deque[Dict[str, str]] = field(default_factory=deque)
    soft_cap: int = 18
    merge_batch: int = 6

    def append(self, role: Role, body: str, stamp: str) -> None:
        self.turns.append({"role": role, "content": body, "recorded_at": stamp})
        while len(self.turns) > self.soft_cap:
            self._roll_chunk()

    def _roll_chunk(self) -> None:
        chunk = []
        for _ in range(min(self.merge_batch, len(self.turns))):
            oldest = self.turns.popleft()
            chunk.append(f"{oldest['role']}: {_clip(oldest['content'], 220)}")
        merged = " ~ ".join(chunk)
        prefix = "[earlier dialogue merged] "
        if self.rolling_note:
            self.rolling_note = f"{self.rolling_note}\n{prefix}{merged}"
        else:
            self.rolling_note = f"{prefix}{merged}"
        self.rolling_note = self.rolling_note[-2400:]

    def view(self, tail: int = 40) -> Tuple[str, List[Dict[str, str]]]:
        items = list(self.turns)[-tail:]
        return self.rolling_note, items


class TranscriptBuffer:
    """Conversation retention using bounded deque rolls instead of character-ratio budgets."""

    def __init__(self) -> None:
        self._sessions: Dict[str, _SessionSlice] = {}

    def append(self, session_key: str, role: Role, body: str, stamp: str | None = None) -> str:
        if session_key not in self._sessions:
            self._sessions[session_key] = _SessionSlice()
        ts = stamp or datetime.now(timezone.utc).isoformat()
        self._sessions[session_key].append(role, body, ts)
        note, _ = self._sessions[session_key].view()
        return note

    def snapshot(self, session_key: str, tail: int = 40) -> Tuple[str, List[Dict[str, str]]]:
        if session_key not in self._sessions:
            return "", []
        return self._sessions[session_key].view(tail=tail)

    def reset(self, session_key: str) -> bool:
        existed = session_key in self._sessions
        if existed:
            del self._sessions[session_key]
        return existed
