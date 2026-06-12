"""Static ship design catalog for the MVP.

A modernized simplification of Stars!' component-slot ship designer:
players unlock designs from this fixed catalog by researching tech levels.
"""

from __future__ import annotations

from typing import Dict

from ..models.fleet import ShipDesign
from ..models.player import Player

SCOUT = ShipDesign(
    id=1,
    name="Scout",
    fuel_capacity=100,
    scanner_range=60.0,
    attack=0,
    hit_points=20,
    cargo_capacity=0,
    cost_resources=20,
    cost_ironium=8,
    cost_boranium=4,
    cost_germanium=4,
)

COLONY_SHIP = ShipDesign(
    id=2,
    name="Colony Ship",
    fuel_capacity=200,
    scanner_range=30.0,
    attack=0,
    hit_points=40,
    cargo_capacity=250,
    is_colonizer=True,
    cost_resources=50,
    cost_ironium=20,
    cost_boranium=10,
    cost_germanium=20,
    tech_requirements={"construction": 1},
)

FREIGHTER = ShipDesign(
    id=3,
    name="Freighter",
    fuel_capacity=250,
    scanner_range=30.0,
    attack=0,
    hit_points=60,
    cargo_capacity=500,
    cost_resources=40,
    cost_ironium=25,
    cost_boranium=5,
    cost_germanium=10,
    tech_requirements={"construction": 2},
)

FRIGATE = ShipDesign(
    id=4,
    name="Frigate",
    fuel_capacity=150,
    scanner_range=40.0,
    attack=10,
    hit_points=80,
    cost_resources=60,
    cost_ironium=30,
    cost_boranium=20,
    cost_germanium=10,
    tech_requirements={"weapons": 2},
)

DESTROYER = ShipDesign(
    id=5,
    name="Destroyer",
    fuel_capacity=200,
    scanner_range=40.0,
    attack=25,
    hit_points=160,
    cost_resources=100,
    cost_ironium=50,
    cost_boranium=35,
    cost_germanium=15,
    tech_requirements={"weapons": 4, "construction": 3},
)

CRUISER = ShipDesign(
    id=6,
    name="Cruiser",
    fuel_capacity=300,
    scanner_range=50.0,
    attack=60,
    hit_points=400,
    cost_resources=200,
    cost_ironium=100,
    cost_boranium=70,
    cost_germanium=30,
    tech_requirements={"weapons": 7, "construction": 6},
)

CATALOG: Dict[int, ShipDesign] = {
    d.id: d for d in (SCOUT, COLONY_SHIP, FREIGHTER, FRIGATE, DESTROYER, CRUISER)
}


def can_build(player: Player, design: ShipDesign) -> bool:
    """Whether the player's tech levels meet a design's requirements."""
    return all(
        player.tech_levels.get(field, 0) >= level
        for field, level in design.tech_requirements.items()
    )
