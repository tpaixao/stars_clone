"""Battle plans and the structured battle log.

A :class:`BattlePlan` rides on each fleet and tells combat how that fleet
behaves; a :class:`BattleRecord` is the engine's per-round account of one
battle, rich enough that a battle-VCR client can replay it without any
combat knowledge of its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# Battle plan vocabulary (the serializer/schemas mirror these literals)
BATTLE_TACTICS = ("attack", "disengage")
TARGET_PRIORITIES = ("any", "armed", "unarmed", "starbase")


@dataclass
class BattlePlan:
    """How a fleet fights: what it shoots first and whether it stays.

    ``tactic`` — "attack" closes and fires; "disengage" withholds fire and
    escapes the battle after ``rules.DISENGAGE_ROUNDS`` rounds (if it lives
    that long). ``primary_target`` is the token class shot first; anything
    else is targeted only when no priority target remains.
    """

    tactic: str = "attack"
    primary_target: str = "armed"


@dataclass
class BattleTokenRecord:
    """One design-token as it entered (and left) a battle."""

    token_id: int
    owner_id: int
    fleet_id: int
    fleet_name: str
    design_id: int
    design_name: str
    initiative: int
    is_starbase: bool
    count_start: int
    count_end: int = 0
    fled: bool = False


@dataclass
class BattleActionRecord:
    """One thing that happened in a battle round.

    ``kind`` is "fire" (token shot at target with one weapon battery) or
    "flee" (token disengaged and left the battle).
    """

    kind: str
    token_id: int
    target_id: Optional[int] = None
    weapon: str = ""  # "beam" | "torpedo" (fire actions)
    range: int = 0  # battle range the shot was fired at
    accuracy: float = 0.0  # resolved torpedo accuracy (torpedoes only)
    damage_shields: int = 0
    damage_armor: int = 0
    ships_destroyed: int = 0


@dataclass
class BattleRoundRecord:
    """One battle round: the range the sides fought at and what happened."""

    round: int  # 1-based
    range: int
    actions: List[BattleActionRecord] = field(default_factory=list)


@dataclass
class BattleRecord:
    """A full battle: participants (tokens) and the per-round action log."""

    id: int
    turn: int
    x: float
    y: float
    planet_id: Optional[int] = None
    tokens: List[BattleTokenRecord] = field(default_factory=list)
    rounds: List[BattleRoundRecord] = field(default_factory=list)
