"""Scripted AI: a pure function from a player-view dict to an orders dict.

Deliberately stateless — everything is derived from the view each turn, with
deterministic tie-breaks (sorted ids), so the bot is reproducible and can run
anywhere the JSON contract is available (in-process, over HTTP, etc.).
It never imports the engine: the view/orders documents ARE the interface.

Strategy outline:
- designs its own ships from the hull/component catalogs (template
  designer): greedy slot fill per role, staging a create_design order
  whenever a strictly better warship/colonizer recipe unlocks
- weapon-mix rule: torpedo recipes (plus Battle Computer) when known enemy
  designs carry shields, beam recipes (plus Jammer) otherwise
- scouts explore toward grid points not covered by known planets
- planets queue mines -> factories -> colony ships / warships (+defenses
  once an enemy has been seen)
- colony ships load colonists at home, fly to the best habitable planet,
  and colonize on arrival
- research construction until a colony design can exist, then walks
  RESEARCH_LADDER (weapons -> construction -> biotech -> electronics ->
  propulsion -> open-ended weapons) so later-milestone tech is reachable
- enemy fleet near an owned planet -> nearest armed fleet responds
- battle plans: warships attack (armed first); unarmed fleets are hopeless
  in any fight, so they carry the disengage tactic and flee battles
- once bombs unlock, designs a bomber, builds one wing, and sends it at
  the nearest scanned enemy planet (bombing is automatic in orbit)
- terraforms owned planets toward the race ideal once the paired tech
  (or the TT trait) unlocks an axis
- once an enemy is seen, builds a minelayer that sits at a planet laying a
  defensive field; routes slow to a safe warp through known enemy fields
- with propulsion tech, builds stargates and gate-jumps defenders home to
  reinforce a threatened gated world instantly
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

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


def _design_attack(design: Dict[str, Any]) -> int:
    return design.get("beam_attack", 0) + design.get("torpedo_attack", 0)


def _fleet_is_armed(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(
        _design_attack(designs.get(s["design_id"], {})) > 0 for s in fleet["ships"]
    )


def _fleet_has_colonizer(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(designs.get(s["design_id"], {}).get("is_colonizer") for s in fleet["ships"])


def _fleet_colonists(fleet: Dict[str, Any]) -> int:
    return sum(s["cargo_colonists"] for s in fleet["ships"])


def _is_moving(fleet: Dict[str, Any]) -> bool:
    return fleet.get("destination_x") is not None


def _at(fleet: Dict[str, Any], planet: Dict[str, Any]) -> bool:
    return _dist(fleet["x"], fleet["y"], planet["x"], planet["y"]) <= 0.1


def _fleet_has_minelayer(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(
        designs.get(s["design_id"], {}).get("mine_laying", 0) > 0 for s in fleet["ships"]
    )


def _orbiting_own_gate(
    fleet: Dict[str, Any], my_planets: List[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """The owned stargate planet the fleet is orbiting, or None."""
    return next(
        (p for p in my_planets if p.get("has_stargate") and _at(fleet, p)), None
    )


def _segment_point_dist(
    x0: float, y0: float, x1: float, y1: float, px: float, py: float
) -> float:
    """Shortest distance from point (px,py) to the segment (x0,y0)->(x1,y1)."""
    dx, dy = x1 - x0, y1 - y0
    if dx == 0 and dy == 0:
        return _dist(x0, y0, px, py)
    t = ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return _dist(x0 + t * dx, y0 + t * dy, px, py)


def _safe_warp(
    view: Dict[str, Any], x0: float, y0: float, x1: float, y1: float, base_warp: int
) -> int:
    """Clamp warp to the slowest safe speed of any field the path crosses.

    Each field carries its own ``safe_warp`` (mine kinds differ — speed
    traps catch fleets that standard fields let through), so the bot reads
    the number off the view instead of assuming one global limit.
    """
    pid = view["player_id"]
    warp = base_warp
    for m in view.get("minefields", []):
        if m.get("owner_id") == pid:
            continue
        safe = m.get("safe_warp", MINE_SAFE_WARP)
        if warp <= safe:
            continue
        if _segment_point_dist(x0, y0, x1, y1, m["x"], m["y"]) <= m.get("radius", 0):
            warp = safe
    return max(1, warp)


def _fleet_fuel_cost(
    view: Dict[str, Any], fleet: Dict[str, Any], dist: float, warp: int
) -> int:
    """Mirror of the engine's mass-based fuel formula (see rules.py)."""
    designs = {d["id"]: d for d in view.get("ship_designs", [])}
    total = 0.0
    for s in fleet.get("ships", []):
        d = designs.get(s.get("design_id"), {})
        curve = d.get("fuel_usage") or []
        if warp <= len(curve):
            usage = curve[warp - 1]
        else:
            usage = warp * warp * 10 * d.get("warp_efficiency", 1.0)
        cargo_kt = (
            s.get("cargo_ironium", 0)
            + s.get("cargo_boranium", 0)
            + s.get("cargo_germanium", 0)
            + -(-s.get("cargo_colonists", 0) // COLONISTS_PER_KT)
        )
        total += dist * usage * (d.get("mass", 0) + cargo_kt)
    if "IFE" in ((view.get("race") or {}).get("lrts") or []):
        total *= IFE_FUEL_FACTOR
    return -(-int(total) // FUEL_COST_DIVISOR)


def _travel_warp(
    view: Dict[str, Any],
    fleet: Dict[str, Any],
    x1: float,
    y1: float,
    base_warp: int,
) -> int:
    """Highest warp <= base the fleet can afford for the trip, mine-clamped.

    Keeps a 10% fuel reserve; warp 1 is always allowed (better to crawl than
    to strand — refueling is free at owned planets).
    """
    dist = _dist(fleet["x"], fleet["y"], x1, y1)
    fuel = sum(s.get("fuel", 0) for s in fleet.get("ships", []))
    warp = base_warp
    while warp > 1 and _fleet_fuel_cost(view, fleet, dist, warp) > fuel * 0.9:
        warp -= 1
    return _safe_warp(view, fleet["x"], fleet["y"], x1, y1, warp)


# --- template designer ---

DESIGN_CAP = 16  # mirrors the engine's rules.DESIGN_CAP
COLONISTS_PER_KT = 100  # contract constant (1 kT cargo = 100 colonists)
# Fallback safe warp for fields whose view entry predates per-kind
# safe_warp (mirrors rules.MINE_TYPES["standard"]["safe_warp"])
MINE_SAFE_WARP = 4
STARGATE_RANGE = 150.0  # mirrors rules.STARGATE_RANGE — keep in sync
STARGATE_PROPULSION_TECH = 4  # mirrors rules.STARGATE_TECH["propulsion"]
FUEL_COST_DIVISOR = 25000  # mirrors rules.FUEL_COST_DIVISOR — keep in sync
IFE_FUEL_FACTOR = 0.85  # mirrors rules.IFE_FUEL_FACTOR — keep in sync
# mirrors rules.TERRAFORM_PAIRED_FIELD — keep in sync
TERRAFORM_PAIRED = {
    "gravity": "propulsion",
    "temperature": "energy",
    "radiation": "weapons",
}

# A move-order waypoint may carry an on-arrival task (contract shape):
#   {"x", "y", "warp_speed", "task": {"kind": "colonize"|"transfer",
#    "planet_id", "ironium", "boranium", "germanium", "colonists"}}
# The bot only uses colonize-on-arrival; the engine validates it on arrival.


def _own_designs(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    pid = view["player_id"]
    return [d for d in view.get("ship_designs", []) if d.get("owner_id") == pid]


def _usable_designs(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Designs this player can actually queue (own + shared, tech met)."""
    return [d for d in view.get("ship_designs", []) if d.get("available")]


def _available_components(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [c for c in view.get("components", []) if c.get("available")]


def _available_hulls(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Buildable SHIP hulls (starbase hulls are never recipe material)."""
    return [
        h
        for h in view.get("hulls", [])
        if h.get("available") and not h.get("is_starbase")
    ]


def _starbase_hull_ids(view: Dict[str, Any]) -> set:
    return {h["id"] for h in view.get("hulls", []) if h.get("is_starbase")}


def _best_engine(comps: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    engines = [c for c in comps if c["slot"] == "engine"]
    return min(engines, key=lambda c: (c["warp_efficiency"], c["id"]), default=None)


def _enemy_designs_shielded(view: Dict[str, Any]) -> bool:
    """Whether any known enemy design carries shields (weapon-mix rule)."""
    pid = view["player_id"]
    return any(
        d.get("shields", 0) > 0
        for d in view.get("ship_designs", [])
        if d.get("owner_id") not in (None, pid)
    )


def _warship_recipe(
    view: Dict[str, Any]
) -> Optional[Tuple[Dict[str, Any], List[Optional[int]], int, bool]]:
    """Greedy warship: biggest weapon hull, best weapon in every weapon slot,
    best armor in defense/general, computer (torpedo) or jammer (beam) in
    electronics. Returns (hull, slot_fills, est. attack, prefers_torpedo)."""
    hulls = [h for h in _available_hulls(view) if "weapon" in h["slots"]]
    comps = _available_components(view)
    engine = _best_engine(comps)
    weapons = [c for c in comps if c["slot"] == "weapon"]
    if not hulls or engine is None or not weapons:
        return None
    hull = max(hulls, key=lambda h: (h["slots"].count("weapon"), h["id"]))

    torpedoes = [c for c in weapons if c.get("kind") == "torpedo"]
    beams = [c for c in weapons if c.get("kind") == "beam"]
    prefer_torpedo = _enemy_designs_shielded(view) and bool(torpedoes)
    pool = torpedoes if prefer_torpedo else (beams or weapons)
    weapon = max(pool, key=lambda c: (c["attack"], -c["id"]))

    armors = [c for c in comps if c["slot"] == "defense" and c.get("armor", 0) > 0]
    armor = max(armors, key=lambda c: (c["armor"], -c["id"]), default=None)

    electronics = [c for c in comps if c["slot"] == "electronics"]
    computers = [c for c in electronics if c.get("computer_bonus", 0) > 0]
    jammers = [c for c in electronics if c.get("jammer_penalty", 0) > 0]
    scanners = [c for c in electronics if c.get("scanner_range", 0) > 0]
    if prefer_torpedo and computers:
        elec = max(computers, key=lambda c: (c["computer_bonus"], -c["id"]))
    elif not prefer_torpedo and jammers:
        elec = max(jammers, key=lambda c: (c["jammer_penalty"], -c["id"]))
    else:
        elec = max(scanners, key=lambda c: (c["scanner_range"], -c["id"]), default=None)

    # Hulls without an electronics slot mount the computer/jammer in the
    # first general slot instead (general accepts any non-engine component)
    elec_in_general = (
        elec is not None
        and "electronics" not in hull["slots"]
        and (elec.get("computer_bonus", 0) > 0 or elec.get("jammer_penalty", 0) > 0)
    )

    fills: List[Optional[int]] = []
    attack = 0
    for slot in hull["slots"]:
        if slot == "engine":
            fills.append(engine["id"])
        elif slot == "weapon":
            fills.append(weapon["id"])
            attack += weapon["attack"]
        elif slot == "defense":
            fills.append(armor["id"] if armor else None)
        elif slot == "electronics":
            fills.append(elec["id"] if elec else None)
        elif slot == "general":
            if elec_in_general:
                fills.append(elec["id"])
                elec_in_general = False
            else:
                fills.append(armor["id"] if armor else None)
        else:  # mechanical
            fills.append(None)
    return hull, fills, attack, prefer_torpedo


def _colonizer_recipe(
    view: Dict[str, Any]
) -> Optional[Tuple[Dict[str, Any], List[Optional[int]], int]]:
    """Greedy colonizer: a hull that can mount the Colonization Module,
    cargo pods everywhere else. Returns (hull, slot_fills, cargo kT)."""
    comps = _available_components(view)
    engine = _best_engine(comps)
    modules = [c for c in comps if c.get("is_colonizer")]
    if engine is None or not modules:
        return None
    module = max(modules, key=lambda c: (c.get("cargo", 0), -c["id"]))
    hulls = [
        h
        for h in _available_hulls(view)
        if any(s in ("mechanical", "general") for s in h["slots"])
    ]
    if not hulls:
        return None
    # Prefer purpose-built colony hulls, then the roomiest mechanical layout
    hull = max(
        hulls,
        key=lambda h: (
            bool(h.get("requires_colonization_module")),
            sum(1 for s in h["slots"] if s in ("mechanical", "general")),
            -h["id"],
        ),
    )
    pods = [
        c
        for c in comps
        if c["slot"] == "mechanical" and c.get("cargo", 0) > 0 and not c.get("is_colonizer")
    ]
    pod = max(pods, key=lambda c: (c["cargo"], -c["id"]), default=None)

    fills: List[Optional[int]] = []
    cargo = 0
    module_placed = False
    for slot in hull["slots"]:
        if slot == "engine":
            fills.append(engine["id"])
        elif slot in ("mechanical", "general"):
            if not module_placed:
                fills.append(module["id"])
                cargo += module.get("cargo", 0)
                module_placed = True
            elif pod is not None:
                fills.append(pod["id"])
                cargo += pod["cargo"]
            else:
                fills.append(None)
        else:
            fills.append(None)
    if not module_placed:
        return None
    return hull, fills, cargo


def _design_bomb_power(design: Dict[str, Any]) -> float:
    return design.get("bomb_kill_pct", 0.0) + design.get("bomb_smart_pct", 0.0)


def _fleet_has_bombs(fleet: Dict[str, Any], designs: Dict[int, Dict[str, Any]]) -> bool:
    return any(
        _design_bomb_power(designs.get(s["design_id"], {})) > 0
        or designs.get(s["design_id"], {}).get("bomb_min_kill", 0) > 0
        for s in fleet["ships"]
    )


def _bomber_recipe(
    view: Dict[str, Any]
) -> Optional[Tuple[Dict[str, Any], List[Optional[int]], float]]:
    """Greedy bomber: a bomb-bay hull with the best bomb in every bay,
    armor in defense slots. Returns (hull, slot_fills, kill fraction)."""
    hulls = [h for h in _available_hulls(view) if "bomb" in h["slots"]]
    comps = _available_components(view)
    engine = _best_engine(comps)
    bombs = [c for c in comps if c["slot"] == "bomb"]
    if not hulls or engine is None or not bombs:
        return None
    hull = max(hulls, key=lambda h: (h["slots"].count("bomb"), h["id"]))
    bomb = max(
        bombs,
        key=lambda c: (c.get("bomb_kill_pct", 0.0), c.get("bomb_min_kill", 0), -c["id"]),
    )
    armors = [c for c in comps if c["slot"] == "defense" and c.get("armor", 0) > 0]
    armor = max(armors, key=lambda c: (c["armor"], -c["id"]), default=None)

    fills: List[Optional[int]] = []
    kill = 0.0
    for slot in hull["slots"]:
        if slot == "engine":
            fills.append(engine["id"])
        elif slot == "bomb":
            fills.append(bomb["id"])
            kill += bomb.get("bomb_kill_pct", 0.0)
        elif slot == "defense":
            fills.append(armor["id"] if armor else None)
        else:
            fills.append(None)
    return hull, fills, kill


def _minelayer_recipe(
    view: Dict[str, Any]
) -> Optional[Tuple[Dict[str, Any], List[Optional[int]], int]]:
    """Greedy minelayer: a non-colony hull with a mechanical/general slot for
    the Mine Dispenser. Returns (hull, slot_fills, mines/turn)."""
    comps = _available_components(view)
    engine = _best_engine(comps)
    dispensers = [c for c in comps if c.get("mine_laying", 0) > 0]
    if engine is None or not dispensers:
        return None
    disp = max(dispensers, key=lambda c: (c["mine_laying"], -c["id"]))
    hulls = [
        h
        for h in _available_hulls(view)
        if not h.get("requires_colonization_module")
        and any(s in ("mechanical", "general") for s in h["slots"])
    ]
    if not hulls:
        return None
    hull = min(
        hulls,
        key=lambda h: (h["cost_resources"], h["id"]),  # cheapest viable carrier
    )
    fills: List[Optional[int]] = []
    placed = False
    for slot in hull["slots"]:
        if slot == "engine":
            fills.append(engine["id"])
        elif slot in ("mechanical", "general") and not placed:
            fills.append(disp["id"])
            placed = True
        else:
            fills.append(None)
    if not placed:
        return None
    return hull, fills, disp["mine_laying"]


def _plan_design_orders(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Stage create_design orders when a strictly better recipe exists.

    "Strictly better" gates the churn: once the best recipe at the current
    tech is created, the same recipe never gets re-staged, so the bot only
    spends design slots when research actually unlocked something.
    """
    orders: List[Dict[str, Any]] = []
    capacity = DESIGN_CAP - len(_own_designs(view))
    usable = _usable_designs(view)

    colonizer = _colonizer_recipe(view)
    if colonizer is not None and capacity > 0:
        hull, fills, cargo = colonizer
        best_existing = max(
            (d.get("cargo_capacity", 0) for d in usable if d.get("is_colonizer")),
            default=-1,
        )
        if cargo > best_existing:
            orders.append(
                {
                    "type": "create_design",
                    "name": f"Colonizer C{cargo}",
                    "hull_id": hull["id"],
                    "slot_fills": fills,
                }
            )
            capacity -= 1

    warship = _warship_recipe(view)
    if warship is not None and capacity > 0:
        hull, fills, attack, prefer_torpedo = warship
        # Compare against existing designs of the same weapon preference
        rivals = [
            d
            for d in usable
            if _design_attack(d) > 0
            and (
                d.get("torpedo_attack", 0) >= d.get("beam_attack", 0)
                if prefer_torpedo
                else d.get("beam_attack", 0) >= d.get("torpedo_attack", 0)
            )
        ]
        best_existing = max((_design_attack(d) for d in rivals), default=0)
        if attack > best_existing:
            orders.append(
                {
                    "type": "create_design",
                    "name": f"Warship W{attack}",
                    "hull_id": hull["id"],
                    "slot_fills": fills,
                }
            )
            capacity -= 1

    minelayer = _minelayer_recipe(view)
    if minelayer is not None and capacity > 0:
        hull, fills, rate = minelayer
        if not any(d.get("mine_laying", 0) > 0 for d in usable):
            orders.append(
                {
                    "type": "create_design",
                    "name": f"Minelayer M{rate}",
                    "hull_id": hull["id"],
                    "slot_fills": fills,
                }
            )
            capacity -= 1

    bomber = _bomber_recipe(view)
    if bomber is not None and capacity > 0:
        hull, fills, kill = bomber
        best_existing = max(
            (_design_bomb_power(d) for d in usable), default=0.0
        )
        if kill > best_existing:
            orders.append(
                {
                    "type": "create_design",
                    "name": f"Bomber B{round(kill * 1000)}",
                    "hull_id": hull["id"],
                    "slot_fills": fills,
                }
            )
    return orders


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

    # --- ship designs: stage upgrades, pick the best buildable per role ---
    orders.extend(_plan_design_orders(view))

    sb_hull_ids = _starbase_hull_ids(view)
    all_usable = _usable_designs(view)
    # Cheapest buildable starbase design (for colonies without a dock)
    starbase_design = min(
        (d for d in all_usable if d.get("hull_id") in sb_hull_ids),
        key=lambda d: (d.get("cost_resources", 0), d["id"]),
        default=None,
    )
    usable_designs = [
        d for d in all_usable if d.get("hull_id") not in sb_hull_ids
    ]
    colony_design = max(
        (d for d in usable_designs if d.get("is_colonizer")),
        key=lambda d: (d.get("cargo_capacity", 0), d["id"]),
        default=None,
    )
    # Newest best warship (ties go to the most recently created design)
    warship_design = max(
        (d for d in usable_designs if _design_attack(d) > 0),
        key=lambda d: (_design_attack(d), d["id"]),
        default=None,
    )
    minelayer_design = max(
        (d for d in usable_designs if d.get("mine_laying", 0) > 0),
        key=lambda d: (d.get("mine_laying", 0), d["id"]),
        default=None,
    )
    bomber_design = max(
        (
            d
            for d in usable_designs
            if _design_bomb_power(d) > 0 or d.get("bomb_min_kill", 0) > 0
        ),
        key=lambda d: (_design_bomb_power(d), d["id"]),
        default=None,
    )
    scout_design = next(
        (
            d
            for d in sorted(usable_designs, key=lambda d: d["id"])
            if _design_attack(d) == 0
            and not d.get("is_colonizer")
            and d.get("mine_laying", 0) == 0
            and _design_bomb_power(d) == 0
            and d.get("bomb_min_kill", 0) == 0
        ),
        None,
    )

    # --- classify fleets ---
    colony_fleets = [f for f in my_fleets if _fleet_has_colonizer(f, designs)]
    minelayer_fleets = [f for f in my_fleets if _fleet_has_minelayer(f, designs)]
    bomber_fleets = [f for f in my_fleets if _fleet_has_bombs(f, designs)]
    armed_fleets = [f for f in my_fleets if _fleet_is_armed(f, designs)]

    # --- battle plans: warships stand and fight, everything else flees ---
    # (an unarmed fleet is hopeless in any battle; plans persist on the
    # fleet, so an order is staged only when the stance actually changes)
    for fleet in my_fleets:
        desired = "attack" if _fleet_is_armed(fleet, designs) else "disengage"
        current = (fleet.get("battle_plan") or {}).get("tactic", "attack")
        if current != desired:
            orders.append(
                {
                    "type": "battle_plan",
                    "fleet_id": fleet["id"],
                    "tactic": desired,
                    "primary_target": "armed",
                }
            )
    scout_fleets = [
        f
        for f in my_fleets
        if f not in colony_fleets
        and f not in minelayer_fleets
        and f not in bomber_fleets
        and not _fleet_is_armed(f, designs)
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
            src_gate = _orbiting_own_gate(defender, my_planets)
            if (
                src_gate is not None
                and threatened.get("has_stargate")
                and _dist(
                    src_gate["x"], src_gate["y"], threatened["x"], threatened["y"]
                )
                <= STARGATE_RANGE
            ):
                # Reinforce instantly through the stargate network.
                orders.append(
                    {
                        "type": "gate_jump",
                        "fleet_id": defender["id"],
                        "target_planet_id": threatened["id"],
                    }
                )
            else:
                orders.append(
                    {
                        "type": "move",
                        "fleet_id": defender["id"],
                        "destination_x": threatened["x"],
                        "destination_y": threatened["y"],
                        "warp_speed": _travel_warp(
                            view,
                            defender,
                            threatened["x"],
                            threatened["y"],
                            RESPONSE_WARP,
                        ),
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
                # Fly there and colonize on arrival in one order, instead of
                # flying this turn and issuing a separate colonize next turn.
                orders.append(
                    {
                        "type": "move",
                        "fleet_id": fleet["id"],
                        "waypoints": [
                            {
                                "x": target["x"],
                                "y": target["y"],
                                "warp_speed": _travel_warp(
                                    view,
                                    fleet,
                                    target["x"],
                                    target["y"],
                                    CRUISE_WARP,
                                ),
                                "task": {
                                    "kind": "colonize",
                                    "planet_id": target["id"],
                                },
                            }
                        ],
                    }
                )
        else:
            # Empty colony ship: load colonists at a populous owned planet
            # (never more than the fleet's cargo holds)
            capacity_colonists = sum(
                designs.get(s["design_id"], {}).get("cargo_capacity", 0)
                for s in fleet["ships"]
            ) * COLONISTS_PER_KT
            to_load = min(COLONISTS_TO_LOAD, capacity_colonists)
            source = next(
                (
                    p
                    for p in my_planets
                    if _at(fleet, p) and p["population"] >= MIN_HOME_POPULATION + to_load
                ),
                None,
            )
            if source is not None and to_load > 0:
                orders.append(
                    {
                        "type": "transfer",
                        "fleet_id": fleet["id"],
                        "planet_id": source["id"],
                        "colonists": to_load,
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
                            "warp_speed": _travel_warp(
                                view,
                                fleet,
                                best_source["x"],
                                best_source["y"],
                                CRUISE_WARP,
                            ),
                        }
                    )

    # --- minelayers: sit at the nearest owned planet and lay a field ---
    for fleet in minelayer_fleets:
        if not my_planets:
            break
        base = min(
            my_planets,
            key=lambda p: (_dist(fleet["x"], fleet["y"], p["x"], p["y"]), p["id"]),
        )
        if _at(fleet, base):
            if not fleet.get("laying_mines"):
                orders.append(
                    {"type": "lay_mines", "fleet_id": fleet["id"], "active": True}
                )
        elif not _is_moving(fleet):
            orders.append(
                {
                    "type": "move",
                    "fleet_id": fleet["id"],
                    "destination_x": base["x"],
                    "destination_y": base["y"],
                    "warp_speed": _travel_warp(
                        view, fleet, base["x"], base["y"], CRUISE_WARP
                    ),
                }
            )

    # --- bombers: fly to the nearest scanned enemy planet and pound it ---
    # (bombing itself is automatic each turn the bomber orbits an
    # undefended enemy planet; a starbase or armed garrison blocks it)
    enemy_planets = [
        p
        for p in scanned_planets
        if p.get("owner_id") not in (None, view["player_id"])
    ]
    for fleet in bomber_fleets:
        if _is_moving(fleet) or not enemy_planets:
            continue
        target = min(
            enemy_planets,
            key=lambda p: (_dist(fleet["x"], fleet["y"], p["x"], p["y"]), p["id"]),
        )
        if not _at(fleet, target):
            orders.append(
                {
                    "type": "move",
                    "fleet_id": fleet["id"],
                    "destination_x": target["x"],
                    "destination_y": target["y"],
                    "warp_speed": _travel_warp(
                        view, fleet, target["x"], target["y"], CRUISE_WARP
                    ),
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
                "warp_speed": _travel_warp(
                    view, fleet, target[0], target[1], CRUISE_WARP
                ),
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
    have_minelayer = bool(minelayer_fleets) or any(
        item["item_type"] == "ship"
        and minelayer_design
        and item.get("design_id") == minelayer_design["id"]
        for p in my_planets
        for item in p.get("production_queue", [])
    )
    want_minelayer = enemy_seen and minelayer_design is not None and not have_minelayer
    have_bomber = bool(bomber_fleets) or any(
        item["item_type"] == "ship"
        and bomber_design
        and item.get("design_id") == bomber_design["id"]
        for p in my_planets
        for item in p.get("production_queue", [])
    )
    want_bomber = enemy_seen and bomber_design is not None and not have_bomber

    # Terraform axes worth a click on a planet: tech (or TT) unlocks the
    # axis and the planet is off this race's ideal there.
    race = view.get("race") or {}
    tech = view.get("tech_levels", {})
    tt = "TT" in (race.get("lrts") or [])
    immunities = set(race.get("immunities") or [])

    def terraform_axes(planet: Dict[str, Any]) -> List[str]:
        axes = []
        for axis, paired in TERRAFORM_PAIRED.items():
            if axis in immunities:
                continue
            unlocked = tt or (
                tech.get("biotechnology", 0) > 0 and tech.get(paired, 0) > 0
            )
            if unlocked and planet.get(axis) != race.get(f"ideal_{axis}", 50):
                axes.append(axis)
        return axes
    gate_tech_met = (
        view.get("tech_levels", {}).get("propulsion", 0) >= STARGATE_PROPULSION_TECH
    )
    building_stargate = any(
        item["item_type"] == "stargate"
        for p in my_planets
        for item in p.get("production_queue", [])
    )
    want_stargate = enemy_seen and gate_tech_met and not building_stargate
    for planet in my_planets:
        if planet.get("production_queue"):
            continue
        items = _plan_production(
            planet,
            colony_design=colony_design,
            warship_design=warship_design,
            scout_design=scout_design,
            minelayer_design=minelayer_design,
            bomber_design=bomber_design,
            starbase_design=starbase_design,
            want_colony_ship=bool(colony_targets) and loaded_or_building_colony < 2,
            want_minelayer=want_minelayer,
            want_bomber=want_bomber,
            want_stargate=want_stargate and not planet.get("has_stargate"),
            enemy_seen=enemy_seen,
            terraform_axes=terraform_axes(planet),
        )
        if items:
            if any(i["item_type"] == "ship" and colony_design and i.get("design_id") == colony_design["id"] for i in items):
                loaded_or_building_colony += 1
            if any(
                i["item_type"] == "ship"
                and minelayer_design
                and i.get("design_id") == minelayer_design["id"]
                for i in items
            ):
                want_minelayer = False  # one minelayer is enough
            if any(
                i["item_type"] == "ship"
                and bomber_design
                and i.get("design_id") == bomber_design["id"]
                for i in items
            ):
                want_bomber = False  # one bomber wing at a time
            if any(i["item_type"] == "stargate" for i in items):
                want_stargate = False  # build one gate at a time
            orders.append(
                {"type": "production", "planet_id": planet["id"], "items": items}
            )

    # --- research ---
    desired_field = _research_field(view, colony_design)
    if (
        view.get("research_field") != desired_field
        or view.get("research_budget_pct") != RESEARCH_BUDGET
    ):
        orders.append(
            {"type": "research", "field": desired_field, "budget_pct": RESEARCH_BUDGET}
        )

    return {"turn": view["turn"], "orders": orders}


# Research ladder: (field, level to reach) tried in order, first unmet wins.
# Colonization comes first (construction 1), then enough weapons to arm and
# to unlock bombs, the Bomber hull (construction 4), biotechnology for
# terraforming and smart bombs, electronics for shields/computers, and
# finally open-ended weapons escalation.
RESEARCH_LADDER = (
    ("weapons", 4),
    ("construction", 4),
    ("biotechnology", 3),
    ("electronics", 4),
    ("propulsion", 4),
    ("weapons", 99),
)


def _research_field(
    view: Dict[str, Any], colony_design: Optional[Dict[str, Any]]
) -> str:
    """The field to fund this turn.

    Colonization is the opening priority; after that the bot walks a fixed
    ladder so the later milestones' tech (bombs, bomber hulls, terraforming)
    actually comes within reach instead of pouring everything into weapons.
    """
    if colony_design is None:
        return "construction"
    tech = view.get("tech_levels", {})
    for field, level in RESEARCH_LADDER:
        if tech.get(field, 0) < level:
            return field
    return "weapons"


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
    minelayer_design: Optional[Dict[str, Any]],
    want_colony_ship: bool,
    want_minelayer: bool,
    want_stargate: bool,
    enemy_seen: bool,
    starbase_design: Optional[Dict[str, Any]] = None,
    bomber_design: Optional[Dict[str, Any]] = None,
    want_bomber: bool = False,
    terraform_axes: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Build order for one planet with an empty queue."""
    items: List[Dict[str, Any]] = []
    pop = planet["population"]
    # Ships need an orbital dock: queue one first on dockless colonies, and
    # only queue ships when a dock exists or is queued right here.
    has_dock = planet.get("starbase") is not None
    if not has_dock and starbase_design is not None:
        items.append(
            {
                "item_type": "starbase",
                "design_id": starbase_design["id"],
                "quantity": 1,
            }
        )
        has_dock = True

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

    # One terraform click per unlocked off-ideal axis (the engine skips
    # clicks past the tech limit, so overshooting is harmless)
    for axis in terraform_axes or []:
        items.append({"item_type": f"terraform_{axis}", "quantity": 1})

    if want_stargate and not planet.get("has_stargate"):
        items.append({"item_type": "stargate", "quantity": 1})

    if not has_dock:
        return items  # no dock and none buildable: infrastructure only

    if want_colony_ship and colony_design is not None:
        items.append(
            {"item_type": "ship", "design_id": colony_design["id"], "quantity": 1}
        )
    elif want_minelayer and minelayer_design is not None:
        items.append(
            {"item_type": "ship", "design_id": minelayer_design["id"], "quantity": 1}
        )
    elif want_bomber and bomber_design is not None:
        items.append(
            {"item_type": "ship", "design_id": bomber_design["id"], "quantity": 1}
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
