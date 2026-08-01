"""Hull and component models for the ship designer.

A ship design is a fixed hull (chassis) whose typed slots are filled from a
component catalog. Designs compile down to the aggregate stats on
``ShipDesign`` (see ``stars.engine.shipyard.compile_design``), so combat,
economy, movement, and scanning never look at individual components.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple

# Slot types. A slot of type "general" accepts any non-engine, non-bomb
# component; every other slot accepts only components of exactly its type
# (bombs need dedicated bomb bays — bomber hulls).
SLOT_ENGINE = "engine"
SLOT_WEAPON = "weapon"
SLOT_DEFENSE = "defense"
SLOT_ELECTRONICS = "electronics"
SLOT_MECHANICAL = "mechanical"
SLOT_BOMB = "bomb"
SLOT_GENERAL = "general"

SLOT_TYPES = (
    SLOT_ENGINE,
    SLOT_WEAPON,
    SLOT_DEFENSE,
    SLOT_ELECTRONICS,
    SLOT_MECHANICAL,
    SLOT_BOMB,
    SLOT_GENERAL,
)

# Weapon kinds (drive the beam-vs-torpedo combat model)
WEAPON_BEAM = "beam"
WEAPON_TORPEDO = "torpedo"

# Minefield kinds a dispenser can lay (per-type behavior in engine/rules.py)
MINE_STANDARD = "standard"
MINE_HEAVY = "heavy"
MINE_SPEED_TRAP = "speed_trap"


@dataclass(frozen=True)
class Hull:
    """A ship chassis: base stats plus a typed slot layout."""

    id: int
    name: str
    base_armor: int  # base hit points of the bare hull
    base_fuel: int
    slots: Tuple[str, ...]  # slot type per slot index
    mass: int = 0  # bare hull mass in kT (fuel burn scales with mass)
    cost_resources: int = 0
    cost_ironium: int = 0
    cost_boranium: int = 0
    cost_germanium: int = 0
    tech_requirements: Dict[str, int] = field(default_factory=dict)
    # Colony hulls must mount a Colonization Module to be a valid design
    requires_colonization_module: bool = False
    base_scanner: float = 25.0
    # Combat firing order: higher-initiative designs shoot first each round
    initiative: int = 0
    # Starbase hulls: immobile orbital structures built via the "starbase"
    # production item. dock_capacity gates SHIP production at the planet:
    # 0 = cannot build ships, -1 = unlimited, else max buildable ship mass.
    is_starbase: bool = False
    dock_capacity: int = 0


@dataclass(frozen=True)
class Component:
    """One mountable component. Only the fields for its slot type are set."""

    id: int
    name: str
    slot: str  # one of SLOT_TYPES except "general"
    cost_resources: int = 0
    cost_ironium: int = 0
    cost_boranium: int = 0
    cost_germanium: int = 0
    tech_requirements: Dict[str, int] = field(default_factory=dict)
    mass: int = 0  # kT this component adds to the ship
    # Engine: fuel cost multiplier (lower is better) and extra tankage
    warp_efficiency: float = 0.0
    fuel_bonus: int = 0
    # Engine: fuel-usage factor per warp 1..10 (index warp-1). Fuel burned =
    # distance * usage[warp] * ship mass / rules.FUEL_COST_DIVISOR. A zero
    # entry means travel at that warp is free (ramscoops).
    fuel_usage: Tuple[int, ...] = ()
    # Weapon
    kind: str = ""  # WEAPON_BEAM | WEAPON_TORPEDO
    attack: int = 0
    accuracy: float = 0.0  # base torpedo accuracy (torpedoes only)
    # Range class: a weapon may fire while the battle range is <= this.
    # Battles open at rules.BATTLE_START_RANGE and close 1 per round, so
    # longer-ranged weapons get the opening rounds to themselves.
    range: int = 0
    # Extra firing initiative granted to the design (battle computers)
    initiative: int = 0
    # Defense: armor adds permanent hp, shields regenerate between battles
    armor: int = 0
    shield: int = 0
    # Electronics
    scanner_range: float = 0.0
    computer_bonus: float = 0.0  # +own-side torpedo accuracy
    jammer_penalty: float = 0.0  # -enemy torpedo accuracy
    # Penetrating scanner: reveals planet details (not fleets) at this range
    penetrating_range: float = 0.0
    # Cloaking: fraction by which enemy scanner ranges shrink against a
    # fleet carrying this. Tachyon detectors claw that fraction back.
    cloak: float = 0.0
    tachyon: float = 0.0
    # Mechanical
    cargo: int = 0
    is_colonizer: bool = False
    mine_laying: int = 0  # mines deposited per turn while laying
    mine_type: str = ""  # minefield kind this dispenser lays
    mining_rate: int = 0  # kT of ore a robot digs per turn while remote mining
    # Bomb (planetary bombing, M6): kill fraction of population per run,
    # minimum colonists killed per run, installations destroyed per run.
    # Smart bombs halve the defense coverage applied against them but
    # destroy no installations.
    bomb_kill_pct: float = 0.0
    bomb_min_kill: int = 0
    bomb_installations: int = 0
    bomb_smart: bool = False

    def fits_slot(self, slot_type: str) -> bool:
        """Whether this component may be mounted in a slot of the given type."""
        if slot_type == SLOT_GENERAL:
            return self.slot not in (SLOT_ENGINE, SLOT_BOMB)
        return self.slot == slot_type
