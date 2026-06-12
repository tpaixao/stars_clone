"""Scripted AI: a pure function from a player-view dict to an orders dict.

Deliberately stateless — everything is derived from the view each turn, with
deterministic tie-breaks (sorted ids), so the bot is reproducible and can run
anywhere the JSON contract is available (in-process, over HTTP, etc.).
It never imports the engine: the view/orders documents ARE the interface.

Strategy outline:
- scouts explore toward grid points not covered by known planets
- planets queue mines -> factories -> colony ships / warships (+defenses
  once an enemy has been seen)
- colony ships load colonists at home, fly to the best habitable planet,
  and colonize on arrival
- research construction until the Colony Ship unlocks, then weapons
- enemy fleet near an owned planet -> nearest armed fleet responds
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

MIN_COLONY_HAB = 20
EXPLORE_GRID_SPACING = 60.0
KNOWN_RADIUS = 40.0  # a grid point within this range of a known planet is "explored"
THREAT_RANGE = 60.0
CRUISE_WARP = 5
RESPONSE_WARP = 7
RESEARCH_BUDGET = 15
COLONISTS_TO_LOAD = 25_000
MIN_HOME_POPULATION = 60_000  # don't drain a planet below this by loading colonists


def _dist(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


def _designs_by_id(view: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    return {d["id"]: d for d in view.get("ship_designs", [])}


def _fleet_is_armed(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(designs.get(s["design_id"], {}).get("attack", 0) > 0 for s in fleet["ships"])


def _fleet_has_colonizer(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(designs.get(s["design_id"], {}).get("is_colonizer") for s in fleet["ships"])


def _fleet_colonists(fleet: Dict[str, Any]) -> int:
    return sum(s["cargo_colonists"] for s in fleet["ships"])


def _is_moving(fleet: Dict[str, Any]) -> bool:
    return fleet.get("destination_x") is not None


def _at(fleet: Dict[str, Any], planet: Dict[str, Any]) -> bool:
    return _dist(fleet["x"], fleet["y"], planet["x"], planet["y"]) <= 0.1


def compute_orders(view: Dict[str, Any]) -> Dict[str, Any]:
    """Produce a full orders document for the current turn."""
    orders: List[Dict[str, Any]] = []
    designs = _designs_by_id(view)
    my_planets = sorted(view.get("my_planets", []), key=lambda p: p["id"])
    my_fleets = sorted(view.get("my_fleets", []), key=lambda f: f["id"])
    scanned_planets = view.get("scanned_planets", [])
    known_planets = view.get("known_planets", [])
    enemy_fleets = view.get("scanned_fleets", [])

    # All planets we have any data on (visible first so live data wins)
    intel: Dict[int, Dict[str, Any]] = {}
    for p in known_planets + scanned_planets + my_planets:
        intel[p["id"]] = p

    colony_targets = sorted(
        (
            p
            for p in intel.values()
            if p.get("owner_id") is None and p.get("hab", 0) >= MIN_COLONY_HAB
        ),
        key=lambda p: (-p.get("hab", 0), p["id"]),
    )

    colony_design = next(
        (d for d in view.get("ship_designs", []) if d.get("is_colonizer") and d.get("available")),
        None,
    )
    warship_design = max(
        (d for d in view.get("ship_designs", []) if d.get("attack", 0) > 0 and d.get("available")),
        key=lambda d: d["attack"],
        default=None,
    )
    scout_design = next(
        (
            d
            for d in sorted(view.get("ship_designs", []), key=lambda d: d["id"])
            if d.get("available") and d.get("attack", 0) == 0 and not d.get("is_colonizer")
        ),
        None,
    )

    # --- classify fleets ---
    colony_fleets = [f for f in my_fleets if _fleet_has_colonizer(f, designs)]
    armed_fleets = [f for f in my_fleets if _fleet_is_armed(f, designs)]
    scout_fleets = [
        f
        for f in my_fleets
        if f not in colony_fleets and not _fleet_is_armed(f, designs)
    ]

    # --- threat response: enemy fleet near an owned planet ---
    threatened: Optional[Dict[str, Any]] = None
    for planet in my_planets:
        for enemy in enemy_fleets:
            if _dist(enemy["x"], enemy["y"], planet["x"], planet["y"]) <= THREAT_RANGE:
                threatened = planet
                break
        if threatened:
            break
    if threatened and armed_fleets:
        defender = min(
            armed_fleets,
            key=lambda f: (_dist(f["x"], f["y"], threatened["x"], threatened["y"]), f["id"]),
        )
        if not _at(defender, threatened):
            orders.append(
                {
                    "type": "move",
                    "fleet_id": defender["id"],
                    "destination_x": threatened["x"],
                    "destination_y": threatened["y"],
                    "warp_speed": RESPONSE_WARP,
                }
            )

    # --- colony ships: load -> fly -> colonize ---
    available_targets = list(colony_targets)
    for fleet in colony_fleets:
        colonists = _fleet_colonists(fleet)
        if colonists > 0:
            target = None
            for candidate in available_targets:
                target = candidate
                break
            if target is None:
                continue
            available_targets.remove(target)
            if _at(fleet, target):
                orders.append(
                    {"type": "colonize", "fleet_id": fleet["id"], "planet_id": target["id"]}
                )
            elif not _is_moving(fleet):
                orders.append(
                    {
                        "type": "move",
                        "fleet_id": fleet["id"],
                        "destination_x": target["x"],
                        "destination_y": target["y"],
                        "warp_speed": CRUISE_WARP,
                    }
                )
        else:
            # Empty colony ship: load colonists at a populous owned planet
            source = next(
                (
                    p
                    for p in my_planets
                    if _at(fleet, p) and p["population"] >= MIN_HOME_POPULATION + COLONISTS_TO_LOAD
                ),
                None,
            )
            if source is not None:
                orders.append(
                    {
                        "type": "transfer",
                        "fleet_id": fleet["id"],
                        "planet_id": source["id"],
                        "colonists": COLONISTS_TO_LOAD,
                    }
                )
            elif not _is_moving(fleet) and my_planets:
                best_source = max(
                    my_planets, key=lambda p: (p["population"], -p["id"])
                )
                if not _at(fleet, best_source):
                    orders.append(
                        {
                            "type": "move",
                            "fleet_id": fleet["id"],
                            "destination_x": best_source["x"],
                            "destination_y": best_source["y"],
                            "warp_speed": CRUISE_WARP,
                        }
                    )

    # --- scouts: explore uncovered grid points ---
    galaxy = view.get("galaxy", {"width": 200, "height": 200})
    grid = _exploration_grid(galaxy["width"], galaxy["height"])
    covered = [(p["x"], p["y"]) for p in intel.values()]
    open_points = [
        g
        for g in grid
        if all(_dist(g[0], g[1], cx, cy) > KNOWN_RADIUS for cx, cy in covered)
    ]
    taken: List[tuple] = []
    for fleet in scout_fleets:
        if _is_moving(fleet):
            continue
        candidates = [g for g in open_points if g not in taken]
        if not candidates:
            break
        target = min(
            candidates, key=lambda g: _dist(fleet["x"], fleet["y"], g[0], g[1])
        )
        taken.append(target)
        orders.append(
            {
                "type": "move",
                "fleet_id": fleet["id"],
                "destination_x": target[0],
                "destination_y": target[1],
                "warp_speed": CRUISE_WARP,
            }
        )

    # --- production ---
    enemy_seen = bool(enemy_fleets) or any(
        p.get("owner_id") not in (None, view["player_id"]) for p in scanned_planets
    )
    loaded_or_building_colony = sum(
        1 for f in colony_fleets
    ) + sum(
        1
        for p in my_planets
        for item in p.get("production_queue", [])
        if item["item_type"] == "ship"
        and colony_design
        and item.get("design_id") == colony_design["id"]
    )
    for planet in my_planets:
        if planet.get("production_queue"):
            continue
        items = _plan_production(
            planet,
            colony_design=colony_design,
            warship_design=warship_design,
            scout_design=scout_design,
            want_colony_ship=bool(colony_targets) and loaded_or_building_colony < 2,
            enemy_seen=enemy_seen,
        )
        if items:
            if any(i["item_type"] == "ship" and colony_design and i.get("design_id") == colony_design["id"] for i in items):
                loaded_or_building_colony += 1
            orders.append(
                {"type": "production", "planet_id": planet["id"], "items": items}
            )

    # --- research ---
    desired_field = "construction" if colony_design is None else "weapons"
    if (
        view.get("research_field") != desired_field
        or view.get("research_budget_pct") != RESEARCH_BUDGET
    ):
        orders.append(
            {"type": "research", "field": desired_field, "budget_pct": RESEARCH_BUDGET}
        )

    return {"turn": view["turn"], "orders": orders}


def _exploration_grid(width: float, height: float) -> List[tuple]:
    """Deterministic lattice of exploration waypoints across the galaxy."""
    points = []
    x = EXPLORE_GRID_SPACING / 2
    while x < width:
        y = EXPLORE_GRID_SPACING / 2
        while y < height:
            points.append((x, y))
            y += EXPLORE_GRID_SPACING
        x += EXPLORE_GRID_SPACING
    return points


def _plan_production(
    planet: Dict[str, Any],
    colony_design: Optional[Dict[str, Any]],
    warship_design: Optional[Dict[str, Any]],
    scout_design: Optional[Dict[str, Any]],
    want_colony_ship: bool,
    enemy_seen: bool,
) -> List[Dict[str, Any]]:
    """Build order for one planet with an empty queue."""
    items: List[Dict[str, Any]] = []
    pop = planet["population"]

    max_mines = pop // 1000
    if planet["mines"] < max_mines:
        items.append(
            {"item_type": "mine", "quantity": min(5, max_mines - planet["mines"])}
        )

    max_factories = pop // 2500
    if planet["factories"] < max_factories:
        items.append(
            {
                "item_type": "factory",
                "quantity": min(5, max_factories - planet["factories"]),
            }
        )

    if enemy_seen and planet["defenses"] < 2:
        items.append({"item_type": "defense", "quantity": 2 - planet["defenses"]})

    if want_colony_ship and colony_design is not None:
        items.append(
            {"item_type": "ship", "design_id": colony_design["id"], "quantity": 1}
        )
    elif warship_design is not None and enemy_seen:
        items.append(
            {"item_type": "ship", "design_id": warship_design["id"], "quantity": 1}
        )
    elif not items and scout_design is not None:
        items.append(
            {"item_type": "ship", "design_id": scout_design["id"], "quantity": 1}
        )

    return items
