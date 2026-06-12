"""Research processing."""

from __future__ import annotations

from typing import List, Optional

from ..models.events import GameEvent
from ..models.player import Player
from . import rules


def cost_for_level(level: int) -> int:
    """Resources needed to advance from `level` to `level + 1`."""
    return round(rules.RESEARCH_BASE_COST * (rules.RESEARCH_COST_FACTOR ** level))


def apply_research(
    player: Player, budget: int, turn: int
) -> Optional[GameEvent]:
    """Credit a turn's research budget and advance tech levels.

    Returns an event when a level is gained.
    """
    if budget <= 0:
        return None

    field = player.research_field
    player.research_progress[field] = player.research_progress.get(field, 0) + budget

    gained: List[str] = []
    while player.research_progress[field] >= cost_for_level(player.tech_levels.get(field, 0)):
        player.research_progress[field] -= cost_for_level(player.tech_levels.get(field, 0))
        player.tech_levels[field] = player.tech_levels.get(field, 0) + 1
        gained.append(f"{field} {player.tech_levels[field]}")

    if gained:
        return GameEvent(
            turn=turn,
            kind="research",
            text=f"Research breakthrough: {', '.join(gained)}.",
            player_id=player.id,
        )
    return None
