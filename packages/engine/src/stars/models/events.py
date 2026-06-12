"""Game event messages delivered to players in turn results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class GameEvent:
    """Something that happened during turn processing.

    player_id None means the event is broadcast to all players.
    x/y let clients center the map on the event location.
    """

    turn: int
    kind: str  # e.g. "colonized", "combat", "production", "research", "victory"
    text: str
    player_id: Optional[int] = None
    x: Optional[float] = None
    y: Optional[float] = None
