"""Hull and component catalogs, design compilation and validation.

This module replaces the static design catalog: players create their own
``ShipDesign``s by filling a hull's typed slots from the component catalog.
All hull/component balance numbers live HERE (the catalogs are the
``rules.py`` of the ship designer); cross-cutting constants such as the
design cap stay in ``rules.py``.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from ..models.design import (
    Component,
    Hull,
    MINE_HEAVY,
    MINE_SPEED_TRAP,
    MINE_STANDARD,
    SLOT_BOMB,
    SLOT_ELECTRONICS,
    SLOT_ENGINE,
    SLOT_GENERAL,
    SLOT_MECHANICAL,
    SLOT_WEAPON,
    SLOT_DEFENSE,
    WEAPON_BEAM,
    WEAPON_TORPEDO,
)
from ..models.fleet import ShipDesign, WeaponBattery
from ..models.player import Player
from . import rules

# --- Hull catalog ---

HULLS: Dict[int, Hull] = {
    h.id: h
    for h in (
        Hull(
            id=1,
            name="Scout",
            initiative=1,
            mass=8,
            base_armor=10,
            base_fuel=50,
            slots=(SLOT_ENGINE, SLOT_ELECTRONICS, SLOT_GENERAL),
            cost_resources=8,
            cost_ironium=4,
            cost_boranium=2,
            cost_germanium=2,
        ),
        Hull(
            id=2,
            name="Colony",
            mass=20,
            base_armor=20,
            base_fuel=150,
            slots=(SLOT_ENGINE, SLOT_MECHANICAL, SLOT_GENERAL),
            cost_resources=20,
            cost_ironium=10,
            cost_boranium=5,
            cost_germanium=10,
            tech_requirements={"construction": 1},
            requires_colonization_module=True,
        ),
        Hull(
            id=3,
            name="Freighter",
            mass=25,
            base_armor=30,
            base_fuel=200,
            slots=(SLOT_ENGINE, SLOT_MECHANICAL, SLOT_MECHANICAL, SLOT_GENERAL),
            cost_resources=18,
            cost_ironium=12,
            cost_boranium=2,
            cost_germanium=5,
            tech_requirements={"construction": 2},
        ),
        Hull(
            id=4,
            name="Frigate",
            initiative=4,
            mass=12,
            base_armor=40,
            base_fuel=100,
            slots=(SLOT_ENGINE, SLOT_WEAPON, SLOT_WEAPON, SLOT_DEFENSE, SLOT_GENERAL),
            cost_resources=25,
            cost_ironium=12,
            cost_boranium=8,
            cost_germanium=4,
            tech_requirements={"weapons": 2},
        ),
        Hull(
            id=5,
            name="Destroyer",
            initiative=3,
            mass=30,
            base_armor=80,
            base_fuel=150,
            slots=(
                SLOT_ENGINE,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_ELECTRONICS,
            ),
            cost_resources=45,
            cost_ironium=22,
            cost_boranium=15,
            cost_germanium=7,
            tech_requirements={"weapons": 4, "construction": 3},
        ),
        # Starbase hulls: immobile, no engine slots, built via the
        # "starbase" production item. dock_capacity gates ship production.
        Hull(
            id=7,
            name="Orbital Fort",
            initiative=10,
            mass=0,
            base_armor=100,
            base_fuel=0,
            slots=(SLOT_WEAPON, SLOT_WEAPON, SLOT_DEFENSE, SLOT_DEFENSE),
            cost_resources=40,
            cost_ironium=20,
            cost_boranium=10,
            cost_germanium=10,
            is_starbase=True,
            dock_capacity=0,
        ),
        Hull(
            id=8,
            name="Space Dock",
            initiative=12,
            mass=0,
            base_armor=150,
            base_fuel=0,
            slots=(
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_ELECTRONICS,
            ),
            cost_resources=60,
            cost_ironium=25,
            cost_boranium=10,
            cost_germanium=20,
            tech_requirements={"construction": 2},
            is_starbase=True,
            dock_capacity=120,
        ),
        Hull(
            id=9,
            name="Space Station",
            initiative=14,
            mass=0,
            base_armor=400,
            base_fuel=0,
            slots=(
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_ELECTRONICS,
                SLOT_ELECTRONICS,
                SLOT_GENERAL,
            ),
            cost_resources=150,
            cost_ironium=60,
            cost_boranium=30,
            cost_germanium=40,
            tech_requirements={"construction": 6},
            is_starbase=True,
            dock_capacity=-1,
        ),
        # Miners: the mining-robot carriers for remote mining.
        Hull(
            id=11,
            name="Mini-Miner",
            mass=40,
            base_armor=50,
            base_fuel=180,
            initiative=1,
            slots=(SLOT_ENGINE, SLOT_MECHANICAL, SLOT_MECHANICAL, SLOT_GENERAL),
            cost_resources=25,
            cost_ironium=20,
            cost_boranium=2,
            cost_germanium=5,
            tech_requirements={"construction": 2},
        ),
        Hull(
            id=12,
            name="Miner",
            mass=110,
            base_armor=130,
            base_fuel=500,
            initiative=1,
            slots=(
                SLOT_ENGINE,
                SLOT_ENGINE,
                SLOT_MECHANICAL,
                SLOT_MECHANICAL,
                SLOT_MECHANICAL,
                SLOT_ELECTRONICS,
                SLOT_GENERAL,
            ),
            cost_resources=80,
            cost_ironium=60,
            cost_boranium=5,
            cost_germanium=15,
            tech_requirements={"construction": 6},
        ),
        # Privateer: an armed hauler — cargo with teeth.
        Hull(
            id=13,
            name="Privateer",
            mass=65,
            base_armor=150,
            base_fuel=650,
            initiative=3,
            slots=(
                SLOT_ENGINE,
                SLOT_ENGINE,
                SLOT_MECHANICAL,
                SLOT_MECHANICAL,
                SLOT_WEAPON,
                SLOT_DEFENSE,
                SLOT_ELECTRONICS,
                SLOT_GENERAL,
            ),
            cost_resources=70,
            cost_ironium=45,
            cost_boranium=5,
            cost_germanium=15,
            tech_requirements={"construction": 4},
        ),
        # Bomber: the only hull with bomb bays (bombs fit nowhere else).
        Hull(
            id=10,
            name="Bomber",
            mass=32,
            base_armor=60,
            base_fuel=150,
            slots=(SLOT_ENGINE, SLOT_BOMB, SLOT_BOMB, SLOT_DEFENSE, SLOT_ELECTRONICS),
            cost_resources=35,
            cost_ironium=18,
            cost_boranium=10,
            cost_germanium=8,
            tech_requirements={"construction": 4},
        ),
        Hull(
            id=6,
            name="Cruiser",
            initiative=5,
            mass=90,
            base_armor=200,
            base_fuel=250,
            slots=(
                SLOT_ENGINE,
                SLOT_ENGINE,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_WEAPON,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_DEFENSE,
                SLOT_ELECTRONICS,
                SLOT_GENERAL,
            ),
            cost_resources=90,
            cost_ironium=45,
            cost_boranium=30,
            cost_germanium=14,
            tech_requirements={"weapons": 7, "construction": 6},
        ),
    )
}

# --- Component catalog ---

COMPONENTS: Dict[int, Component] = {
    c.id: c
    for c in (
        # Engines (propulsion-gated). fuel_usage is the per-warp burn factor
        # (index = warp-1; 0 = free travel); warp_efficiency stays as the
        # legacy fallback multiplier for saves without curves.
        Component(
            id=1, name="Settler's Delight", mass=2, slot=SLOT_ENGINE,
            warp_efficiency=1.0,
            fuel_usage=(10, 25, 45, 70, 100, 140, 200, 280, 380, 500),
            cost_resources=4, cost_ironium=2, cost_germanium=2,
        ),
        Component(
            id=2, name="Long Hump 6", mass=9, slot=SLOT_ENGINE,
            warp_efficiency=0.85, fuel_bonus=20,
            fuel_usage=(5, 15, 30, 50, 75, 105, 150, 210, 290, 390),
            cost_resources=8, cost_ironium=4, cost_germanium=3,
            tech_requirements={"propulsion": 1},
        ),
        Component(
            id=3, name="Daddy Long Legs", mass=13, slot=SLOT_ENGINE,
            warp_efficiency=0.70, fuel_bonus=40,
            fuel_usage=(5, 12, 22, 36, 55, 80, 110, 150, 200, 270),
            cost_resources=16, cost_ironium=8, cost_germanium=6,
            tech_requirements={"propulsion": 3},
        ),
        Component(
            id=4, name="Trans-Galactic Drive", mass=25, slot=SLOT_ENGINE,
            warp_efficiency=0.50, fuel_bonus=80,
            fuel_usage=(0, 8, 15, 25, 38, 55, 75, 100, 130, 170),
            cost_resources=32, cost_ironium=14, cost_germanium=12,
            tech_requirements={"propulsion": 6},
        ),
        Component(
            id=27, name="Fuel Mizer", mass=6, slot=SLOT_ENGINE,
            warp_efficiency=0.90, fuel_bonus=10,
            # Ramscoop: scoops its own fuel through warp 4.
            fuel_usage=(0, 0, 0, 0, 35, 120, 175, 235, 360, 420),
            cost_resources=6, cost_ironium=3, cost_germanium=2,
            tech_requirements={"propulsion": 2},
        ),
        # Weapons (weapons-gated). ``range`` is the weapon's range class:
        # battles open at rules.BATTLE_START_RANGE and close 1/round, and a
        # battery fires only once the range has closed to its class — so
        # range-3 torpedoes own the opening rounds (the old standoff).
        Component(
            id=5, name="Laser", mass=1, slot=SLOT_WEAPON,
            kind=WEAPON_BEAM, attack=5, range=1,
            cost_resources=5, cost_boranium=4,
        ),
        Component(
            id=6, name="X-Ray Laser", mass=1, slot=SLOT_WEAPON,
            kind=WEAPON_BEAM, attack=10, range=1,
            cost_resources=9, cost_boranium=7,
            tech_requirements={"weapons": 2},
        ),
        # Torpedo attack tuned in D6 balance pass (was 18/30): with the
        # torpedo-only standoff rounds + shield piercing, equal-cost mirror
        # matches were one-sided above these values.
        Component(
            id=7, name="Beta Torpedo", mass=12, slot=SLOT_WEAPON,
            kind=WEAPON_TORPEDO, attack=15, accuracy=0.65, range=3,
            cost_resources=18, cost_ironium=2, cost_boranium=13,
            tech_requirements={"weapons": 4},
        ),
        Component(
            id=8, name="Delta Torpedo", mass=12, slot=SLOT_WEAPON,
            kind=WEAPON_TORPEDO, attack=25, accuracy=0.75, range=3,
            cost_resources=30, cost_ironium=3, cost_boranium=20,
            tech_requirements={"weapons": 6},
        ),
        Component(
            id=9, name="Heavy Blaster", mass=20, slot=SLOT_WEAPON,
            kind=WEAPON_BEAM, attack=50, range=2,
            cost_resources=40, cost_ironium=5, cost_boranium=25,
            tech_requirements={"weapons": 8},
        ),
        # Defense: armor is permanent hp, shields regenerate between battles
        Component(
            id=10, name="Tritanium Armor", mass=25, slot=SLOT_DEFENSE,
            armor=15,
            cost_resources=5, cost_ironium=5,
        ),
        Component(
            id=11, name="Carbonic Armor", mass=30, slot=SLOT_DEFENSE,
            armor=35,
            cost_resources=10, cost_ironium=9,
            tech_requirements={"construction": 3},
        ),
        Component(
            id=12, name="Neutronium Armor", mass=45, slot=SLOT_DEFENSE,
            armor=70,
            cost_resources=20, cost_ironium=15,
            tech_requirements={"construction": 6},
        ),
        Component(
            id=13, name="Mole-skin Shield", mass=1, slot=SLOT_DEFENSE,
            shield=10,
            cost_resources=4, cost_germanium=3,
            tech_requirements={"electronics": 1},
        ),
        Component(
            id=14, name="Wolverine Shield", mass=2, slot=SLOT_DEFENSE,
            shield=30,
            cost_resources=9, cost_germanium=7,
            tech_requirements={"electronics": 4},
        ),
        Component(
            id=15, name="Bear Neutrino Shield", mass=3, slot=SLOT_DEFENSE,
            shield=60,
            cost_resources=18, cost_germanium=13,
            tech_requirements={"electronics": 7},
        ),
        # Electronics
        Component(
            id=16, name="Bat Scanner", mass=2, slot=SLOT_ELECTRONICS,
            scanner_range=30.0,
            cost_resources=3, cost_germanium=2,
        ),
        Component(
            id=17, name="Rhino Scanner", mass=2, slot=SLOT_ELECTRONICS,
            scanner_range=60.0,
            cost_resources=6, cost_germanium=5,
            tech_requirements={"electronics": 2},
        ),
        Component(
            id=18, name="Battle Computer", mass=1, slot=SLOT_ELECTRONICS,
            computer_bonus=0.15, initiative=1,
            cost_resources=8, cost_germanium=6,
            tech_requirements={"electronics": 3},
        ),
        Component(
            id=19, name="Mole Scanner", mass=2, slot=SLOT_ELECTRONICS,
            scanner_range=90.0,
            cost_resources=12, cost_germanium=9,
            tech_requirements={"electronics": 4},
        ),
        Component(
            id=20, name="Jammer 20", mass=1, slot=SLOT_ELECTRONICS,
            jammer_penalty=0.15,
            cost_resources=10, cost_germanium=8,
            tech_requirements={"electronics": 5},
        ),
        Component(
            id=21, name="Eagle Eye Scanner", mass=3, slot=SLOT_ELECTRONICS,
            scanner_range=130.0,
            cost_resources=24, cost_germanium=16,
            tech_requirements={"electronics": 6},
        ),
        # Mechanical
        Component(
            id=22, name="Cargo Pod", mass=5, slot=SLOT_MECHANICAL,
            cargo=70,
            cost_resources=5, cost_ironium=5, cost_germanium=1,
        ),
        Component(
            id=23, name="Super Cargo Pod", mass=8, slot=SLOT_MECHANICAL,
            cargo=200,
            cost_resources=12, cost_ironium=10, cost_germanium=3,
            tech_requirements={"construction": 3},
        ),
        Component(
            id=24, name="Fuel Tank", mass=3, slot=SLOT_MECHANICAL,
            fuel_bonus=60,
            cost_resources=4, cost_ironium=3,
        ),
        Component(
            id=25, name="Colonization Module", mass=20, slot=SLOT_MECHANICAL,
            cargo=50, is_colonizer=True,
            cost_resources=15, cost_ironium=5, cost_boranium=2, cost_germanium=8,
            tech_requirements={"construction": 1},
        ),
        Component(
            id=26, name="Mine Dispenser", mass=10, slot=SLOT_MECHANICAL,
            mine_laying=40, mine_type=MINE_STANDARD,
            cost_resources=12, cost_ironium=8, cost_boranium=4,
            tech_requirements={"construction": 2},
        ),
        Component(
            id=31, name="Heavy Dispenser", mass=15, slot=SLOT_MECHANICAL,
            mine_laying=30, mine_type=MINE_HEAVY,
            cost_resources=20, cost_ironium=14, cost_boranium=8,
            tech_requirements={"weapons": 5, "construction": 4},
        ),
        Component(
            id=32, name="Speed Trap 20", mass=12, slot=SLOT_MECHANICAL,
            mine_laying=60, mine_type=MINE_SPEED_TRAP,
            cost_resources=18, cost_ironium=10, cost_boranium=6,
            tech_requirements={"propulsion": 4, "construction": 3},
        ),
        # Mining robots (remote mining of uninhabited worlds)
        Component(
            id=33, name="Robo-Miner", mass=80, slot=SLOT_MECHANICAL,
            mining_rate=4,
            cost_resources=30, cost_ironium=30, cost_germanium=7,
            tech_requirements={"construction": 2, "electronics": 1},
        ),
        Component(
            id=34, name="Robo-Super-Miner", mass=100, slot=SLOT_MECHANICAL,
            mining_rate=12,
            cost_resources=60, cost_ironium=50, cost_germanium=15,
            tech_requirements={"construction": 7, "electronics": 4},
        ),
        # Cloaks and counter-intel
        Component(
            id=35, name="Stealth Cloak", mass=2, slot=SLOT_ELECTRONICS,
            cloak=0.35,
            cost_resources=10, cost_ironium=2, cost_germanium=6,
            tech_requirements={"electronics": 3},
        ),
        Component(
            id=36, name="Super-Stealth Cloak", mass=3, slot=SLOT_ELECTRONICS,
            cloak=0.65,
            cost_resources=25, cost_ironium=5, cost_germanium=16,
            tech_requirements={"electronics": 8, "energy": 4},
        ),
        Component(
            id=37, name="Tachyon Detector", mass=1, slot=SLOT_ELECTRONICS,
            tachyon=0.30,
            cost_resources=22, cost_boranium=1, cost_germanium=10,
            tech_requirements={"electronics": 6, "energy": 5},
        ),
        Component(
            id=38, name="Snooper Scanner", mass=4, slot=SLOT_ELECTRONICS,
            scanner_range=150.0, penetrating_range=75.0,
            cost_resources=35, cost_germanium=22,
            tech_requirements={"electronics": 7, "energy": 3},
        ),
        # Late-tech weapons/defense filling out the ladder
        Component(
            id=39, name="Colloidal Phaser", mass=5, slot=SLOT_WEAPON,
            kind=WEAPON_BEAM, attack=26, range=2,
            cost_resources=24, cost_ironium=2, cost_boranium=14,
            tech_requirements={"weapons": 5},
        ),
        Component(
            id=40, name="Epsilon Torpedo", mass=15, slot=SLOT_WEAPON,
            kind=WEAPON_TORPEDO, attack=40, accuracy=0.80, range=4,
            cost_resources=42, cost_ironium=4, cost_boranium=28,
            tech_requirements={"weapons": 9},
        ),
        Component(
            id=41, name="Valanium Armor", mass=50, slot=SLOT_DEFENSE,
            armor=120,
            cost_resources=35, cost_ironium=26,
            tech_requirements={"construction": 9},
        ),
        Component(
            id=42, name="Gorilla Shield", mass=4, slot=SLOT_DEFENSE,
            shield=110,
            cost_resources=32, cost_germanium=22,
            tech_requirements={"electronics": 10},
        ),
        Component(
            id=43, name="Interspace-10 Engine", mass=25, slot=SLOT_ENGINE,
            warp_efficiency=0.45, fuel_bonus=100,
            fuel_usage=(0, 0, 6, 12, 22, 38, 58, 82, 110, 145),
            cost_resources=40, cost_ironium=18, cost_germanium=15,
            tech_requirements={"propulsion": 9},
        ),
        # Bombs (weapons-gated; the Smart Bomb also needs biotechnology).
        # kill_pct is reduced by the target's defense coverage; min_kill is
        # the per-run floor; smart bombs halve effective coverage but
        # destroy no installations.
        Component(
            id=28, name="Lady Finger Bomb", mass=15, slot=SLOT_BOMB,
            bomb_kill_pct=0.006, bomb_min_kill=300, bomb_installations=2,
            cost_resources=10, cost_ironium=1, cost_boranium=9,
            tech_requirements={"weapons": 2},
        ),
        Component(
            id=29, name="M-70 Bomb", mass=15, slot=SLOT_BOMB,
            bomb_kill_pct=0.012, bomb_min_kill=600, bomb_installations=6,
            cost_resources=15, cost_ironium=1, cost_boranium=14,
            tech_requirements={"weapons": 6},
        ),
        Component(
            id=30, name="Smart Bomb", mass=15, slot=SLOT_BOMB,
            bomb_kill_pct=0.013, bomb_smart=True,
            cost_resources=18, cost_ironium=1, cost_boranium=13, cost_germanium=3,
            tech_requirements={"weapons": 5, "biotechnology": 4},
        ),
    )
}

# Starter design every player can build from turn 1
STARTER_NAME = "Pathfinder"
STARTER_HULL_ID = 1  # Scout
STARTER_SLOT_FILLS: List[Optional[int]] = [1, 16, 24]  # Settler's Delight, Bat Scanner, Fuel Tank

# Shared starter starbase pre-built on every homeworld (rebuilding one
# elsewhere requires the Space Dock's construction tech).
STARBASE_STARTER_NAME = "Stardock"
STARBASE_STARTER_HULL_ID = 8  # Space Dock
# Laser, Laser, Tritanium Armor x2, Bat Scanner
STARBASE_STARTER_SLOT_FILLS: List[Optional[int]] = [5, 5, 10, 10, 16]


def is_starbase_design(design: ShipDesign) -> bool:
    """Whether a compiled design sits on a starbase hull."""
    hull = HULLS.get(design.hull_id) if design.hull_id is not None else None
    return bool(hull and hull.is_starbase)


def dock_capacity_of(design: ShipDesign) -> int:
    """Ship-production capacity of a starbase design (see Hull.dock_capacity)."""
    hull = HULLS.get(design.hull_id) if design.hull_id is not None else None
    if hull is None or not hull.is_starbase:
        return 0
    return hull.dock_capacity


def meets_tech(player: Player, tech_requirements: Dict[str, int]) -> bool:
    """Whether the player's tech levels meet a set of requirements."""
    return all(
        player.tech_levels.get(field, 0) >= level
        for field, level in tech_requirements.items()
    )


def can_build(player: Player, design: ShipDesign) -> bool:
    """Whether a player may queue this design for production.

    Requires ownership (or a shared starter design) and the design's
    compiled tech requirements.
    """
    if design.owner_id is not None and design.owner_id != player.id:
        return False
    return meets_tech(player, design.tech_requirements)


def _merged_tech_requirements(
    hull: Hull, components: List[Component]
) -> Dict[str, int]:
    merged: Dict[str, int] = dict(hull.tech_requirements)
    for comp in components:
        for tech_field, level in comp.tech_requirements.items():
            merged[tech_field] = max(merged.get(tech_field, 0), level)
    return merged


def _engine_usage_curve(engine: Component) -> tuple:
    """An engine's per-warp fuel-usage curve (derived when not cataloged)."""
    if engine.fuel_usage:
        return tuple(engine.fuel_usage)
    return tuple(
        round(w * w * 10 * (engine.warp_efficiency or 1.0)) for w in range(1, 11)
    )


def physical_stats(
    hull_id: Optional[int], slot_fills: List[Optional[int]]
) -> tuple:
    """(mass, fuel_usage) for a recipe; used to backfill pre-mass saves.

    Unknown hulls/components (pre-designer legacy dicts) get a nominal mass
    and an empty curve (fuel then falls back to the warp_efficiency formula).
    """
    hull = HULLS.get(hull_id) if hull_id is not None else None
    components = [
        COMPONENTS[cid]
        for cid in slot_fills
        if cid is not None and cid in COMPONENTS
    ]
    mass = (hull.mass if hull else 30) + sum(c.mass for c in components)
    curves = [
        _engine_usage_curve(c) for c in components if c.slot == SLOT_ENGINE
    ]
    fuel_usage = (
        tuple(max(curve[i] for curve in curves) for i in range(10))
        if curves
        else ()
    )
    return mass, fuel_usage


def compile_design(
    name: str,
    hull: Hull,
    slot_fills: List[Optional[int]],
    design_id: int = 0,
    owner_id: Optional[int] = None,
) -> ShipDesign:
    """Compile a hull + slot fills down to aggregate ShipDesign stats.

    Assumes the fills already passed ``validate_design``.
    """
    components = [COMPONENTS[cid] for cid in slot_fills if cid is not None]
    torpedoes = [c for c in components if c.kind == WEAPON_TORPEDO]
    engines = [c for c in components if c.slot == SLOT_ENGINE]
    mass, fuel_usage = physical_stats(hull.id, slot_fills)

    # Weapon batteries: weapons grouped by (kind, range class); combat fires
    # each battery only once the battle range closes to its class.
    battery_map: Dict[tuple, Dict[str, float]] = {}
    for comp in components:
        if comp.kind not in (WEAPON_BEAM, WEAPON_TORPEDO):
            continue
        key = (comp.kind, comp.range)
        entry = battery_map.setdefault(key, {"attack": 0, "accuracy": 0.0})
        entry["attack"] += comp.attack
        entry["accuracy"] = max(entry["accuracy"], comp.accuracy)
    weapons = [
        WeaponBattery(kind, rng, int(entry["attack"]), entry["accuracy"])
        for (kind, rng), entry in sorted(battery_map.items())
    ]

    return ShipDesign(
        id=design_id,
        name=name,
        owner_id=owner_id,
        hull_id=hull.id,
        slot_fills=list(slot_fills),
        fuel_capacity=hull.base_fuel + sum(c.fuel_bonus for c in components),
        scanner_range=max(
            hull.base_scanner,
            max((c.scanner_range for c in components), default=0.0),
        ),
        warp_efficiency=min((c.warp_efficiency for c in engines), default=1.0),
        mass=mass,
        fuel_usage=fuel_usage,
        beam_attack=sum(c.attack for c in components if c.kind == WEAPON_BEAM),
        torpedo_attack=sum(c.attack for c in torpedoes),
        torpedo_accuracy=max((c.accuracy for c in torpedoes), default=0.0),
        computer_bonus=max((c.computer_bonus for c in components), default=0.0),
        jammer_penalty=max((c.jammer_penalty for c in components), default=0.0),
        penetrating_range=max(
            (c.penetrating_range for c in components), default=0.0
        ),
        cloak=min(rules.MAX_CLOAK, max((c.cloak for c in components), default=0.0)),
        tachyon=max((c.tachyon for c in components), default=0.0),
        initiative=hull.initiative + sum(c.initiative for c in components),
        weapons=weapons,
        armor=hull.base_armor + sum(c.armor for c in components),
        shields=sum(c.shield for c in components),
        cargo_capacity=sum(c.cargo for c in components),
        is_colonizer=any(c.is_colonizer for c in components),
        mine_laying=sum(c.mine_laying for c in components),
        # A design lays one kind of field: the heaviest dispenser fitted
        # (ties broken by the catalog's declared order) sets the type.
        mine_type=next(
            (
                c.mine_type
                for c in sorted(components, key=lambda c: -c.mine_laying)
                if c.mine_laying > 0 and c.mine_type
            ),
            rules.DEFAULT_MINE_TYPE,
        ),
        mining_rate=sum(c.mining_rate for c in components),
        bomb_kill_pct=sum(c.bomb_kill_pct for c in components if not c.bomb_smart),
        bomb_smart_pct=sum(c.bomb_kill_pct for c in components if c.bomb_smart),
        bomb_min_kill=sum(c.bomb_min_kill for c in components),
        bomb_installations=sum(c.bomb_installations for c in components),
        cost_resources=hull.cost_resources + sum(c.cost_resources for c in components),
        cost_ironium=hull.cost_ironium + sum(c.cost_ironium for c in components),
        cost_boranium=hull.cost_boranium + sum(c.cost_boranium for c in components),
        cost_germanium=hull.cost_germanium + sum(c.cost_germanium for c in components),
        tech_requirements=_merged_tech_requirements(hull, components),
    )


def validate_design(
    player: Player,
    name: str,
    hull_id: int,
    slot_fills: List[Optional[int]],
    existing_designs: Dict[int, ShipDesign],
) -> List[str]:
    """Validate a prospective design. Returns a list of errors (empty = valid)."""
    errors: List[str] = []

    if not name or not name.strip():
        errors.append("Design name must not be empty")

    hull = HULLS.get(hull_id)
    if hull is None:
        errors.append(f"Unknown hull {hull_id}")
        return errors

    if not meets_tech(player, hull.tech_requirements):
        errors.append(f"Tech requirements not met for {hull.name} hull")

    if len(slot_fills) != len(hull.slots):
        errors.append(
            f"{hull.name} hull has {len(hull.slots)} slots, got {len(slot_fills)} fills"
        )
        return errors

    has_colonizer = False
    for index, (slot_type, fill) in enumerate(zip(hull.slots, slot_fills)):
        if fill is None:
            if slot_type == SLOT_ENGINE:
                errors.append(f"Engine slot {index + 1} must be filled")
            continue
        comp = COMPONENTS.get(fill)
        if comp is None:
            errors.append(f"Unknown component {fill} in slot {index + 1}")
            continue
        if not comp.fits_slot(slot_type):
            errors.append(
                f"{comp.name} does not fit the {slot_type} slot {index + 1}"
            )
        if not meets_tech(player, comp.tech_requirements):
            errors.append(f"Tech requirements not met for {comp.name}")
        if comp.is_colonizer:
            has_colonizer = True

    if hull.requires_colonization_module and not has_colonizer:
        errors.append(f"{hull.name} hull must mount a Colonization Module")

    owned = sum(1 for d in existing_designs.values() if d.owner_id == player.id)
    if owned >= rules.DESIGN_CAP:
        errors.append(f"Design cap reached ({rules.DESIGN_CAP} designs)")

    return errors


def starter_design(design_id: int) -> ShipDesign:
    """The shared starter Scout every player begins with."""
    return compile_design(
        STARTER_NAME,
        HULLS[STARTER_HULL_ID],
        STARTER_SLOT_FILLS,
        design_id=design_id,
        owner_id=None,
    )


def starter_starbase_design(design_id: int) -> ShipDesign:
    """The shared starter Space Dock pre-built on every homeworld."""
    return compile_design(
        STARBASE_STARTER_NAME,
        HULLS[STARBASE_STARTER_HULL_ID],
        STARBASE_STARTER_SLOT_FILLS,
        design_id=design_id,
        owner_id=None,
    )
