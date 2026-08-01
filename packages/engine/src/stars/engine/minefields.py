"""Minefield laying, sweeping, decay, strikes, and detonation.

A minefield is a circular cloud of one **kind** — standard, heavy, or
speed-trap — whose radius grows with its mine count. Each kind has its own
safe warp, hit chance, damage, radius and decay (``rules.MINE_TYPES``);
"standard" reproduces the pre-M7 single type exactly, so old saves (which
load as standard) behave unchanged.

A fleet crossing a field it is not friendly with, above that kind's safe
warp, risks a strike that damages its ships and halts its route. Fields
shrink by decay, by strikes, and — since M7 — by **sweeping**: a stationary
fleet's beam weapons clear mines from enemy fields it sits in. A Space
Demolition player can additionally **detonate** their own standard fields.

All randomness comes from ``game.rng`` so turn processing stays deterministic.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from ..models.events import GameEvent
from ..models.fleet import Fleet
from ..models.minefield import Minefield
from . import combat, rules
from .game import GameState

# A move segment recorded during the movement phase.
MoveSegment = Tuple[Fleet, float, float, float, float, int]


def mine_rules(kind: str) -> dict:
    """Behavior table for a minefield kind (unknown kinds read as standard)."""
    return rules.MINE_TYPES.get(kind, rules.MINE_TYPES[rules.DEFAULT_MINE_TYPE])


def minefield_radius(num_mines: int, kind: str = rules.DEFAULT_MINE_TYPE) -> float:
    """Radius in light-years of a field with the given mine count."""
    return math.sqrt(max(0, num_mines)) * mine_rules(kind)["radius_per_sqrt"]


def _hostile_field(game: GameState, field: Minefield, fleet_owner_id: int) -> bool:
    """Whether a field threatens a fleet (own and friends' mines are safe)."""
    if field.owner_id == fleet_owner_id:
        return False
    owner = game.get_player(field.owner_id)
    return owner is None or owner.relation_to(fleet_owner_id) != "friend"


def _segment_overlap_ly(
    x0: float, y0: float, x1: float, y1: float, cx: float, cy: float, radius: float
) -> float:
    """Length of the segment (x0,y0)->(x1,y1) lying within ``radius`` of (cx,cy)."""
    dx, dy = x1 - x0, y1 - y0
    a = dx * dx + dy * dy
    if a <= 0:  # no travel
        return 0.0
    fx, fy = x0 - cx, y0 - cy
    b = 2 * (dx * fx + dy * fy)
    c = fx * fx + fy * fy - radius * radius
    disc = b * b - 4 * a * c
    if disc < 0:
        return 0.0
    sqrt_disc = math.sqrt(disc)
    t1 = (-b - sqrt_disc) / (2 * a)
    t2 = (-b + sqrt_disc) / (2 * a)
    lo = max(0.0, min(t1, t2))
    hi = min(1.0, max(t1, t2))
    if hi <= lo:
        return 0.0
    return (hi - lo) * math.sqrt(a)


def _damage_fleet(
    game: GameState, fleet: Fleet, damage: int
) -> int:
    """Apply mine damage to a fleet; returns the number of ships destroyed."""
    combat._apply_damage(game, fleet.ships, damage, {}, pierce_shields=True)
    destroyed = [
        s for s in fleet.ships if combat._ship_armor_remaining(game, s) <= 0
    ]
    fleet.ships = [
        s for s in fleet.ships if combat._ship_armor_remaining(game, s) > 0
    ]
    return len(destroyed)


def process_mine_strikes(game: GameState, segments: List[MoveSegment]) -> None:
    """Roll mine strikes for fleets that crossed hostile fields this turn."""
    struck: set = set()  # fleets already halted by a strike this turn
    for fleet, x0, y0, x1, y1, warp in segments:
        if fleet.id in struck:
            continue  # a struck fleet stops; its later stretches never happen
        if game.get_fleet(fleet.id) is None:  # already gone (e.g. colonized)
            continue
        for field in game.minefields:
            if not _hostile_field(game, field, fleet.owner_id):
                continue
            behavior = mine_rules(field.kind)
            if warp <= behavior["safe_warp"]:
                continue
            radius = minefield_radius(field.num_mines, field.kind)
            overlap = _segment_overlap_ly(x0, y0, x1, y1, field.x, field.y, radius)
            if overlap <= 0:
                continue
            # Independent per-LY rolls, compounded over the crossed stretch.
            chance = 1.0 - (1.0 - behavior["hit_chance_per_ly"]) ** overlap
            if game.rng.random() >= chance:
                continue

            # Strike: damage the fleet's armor (mines pierce shields), halt it,
            # and erode the field.
            destroyed = _damage_fleet(game, fleet, behavior["hit_damage"])
            fleet.waypoints.clear()
            field.num_mines = max(0, field.num_mines - behavior["strike_loss"])

            text = (
                f"{fleet.name} hit a {field.kind.replace('_', ' ')} mine field at "
                f"({field.x:.0f}, {field.y:.0f}): {destroyed} ship(s) lost."
            )
            for owner in (fleet.owner_id, field.owner_id):
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="mine_strike",
                        text=text,
                        player_id=owner,
                        x=field.x,
                        y=field.y,
                    )
                )
            if not fleet.ships:
                game.remove_fleet(fleet.id)
            struck.add(fleet.id)
            break  # one strike halts the fleet for the turn

    # Drop any fields eroded to nothing by strikes.
    game.minefields = [m for m in game.minefields if m.num_mines > 0]


def _fleet_mine_laying(game: GameState, fleet: Fleet) -> int:
    """Total mines this fleet deposits per turn (all kinds)."""
    return sum(
        d.mine_laying
        for s in fleet.ships
        for d in [game.ship_designs.get(s.design_id)]
        if d is not None
    )


def _fleet_laying_by_kind(game: GameState, fleet: Fleet) -> dict:
    """Mines deposited per turn, grouped by minefield kind."""
    rates: dict = {}
    for ship in fleet.ships:
        design = game.ship_designs.get(ship.design_id)
        if design is None or design.mine_laying <= 0:
            continue
        kind = design.mine_type or rules.DEFAULT_MINE_TYPE
        rates[kind] = rates.get(kind, 0) + design.mine_laying
    return rates


def process_mine_laying(game: GameState) -> None:
    """Stationary laying fleets deposit mines into new or existing fields.

    Ships lay into a field of their dispenser's kind: a fleet mixing
    dispensers grows one field per kind.
    """
    for fleet in list(game.fleets):
        if not fleet.laying_mines or fleet.is_moving():
            continue
        owner = game.get_player(fleet.owner_id)
        multiplier = (
            rules.SD_MINE_LAYING_FACTOR
            if owner and owner.race.prt == "SD"
            else 1.0
        )
        for kind, rate in sorted(_fleet_laying_by_kind(game, fleet).items()):
            rate = int(rate * multiplier)
            if rate <= 0:
                continue
            target: Optional[Minefield] = None
            for field in game.minefields:
                if field.owner_id != fleet.owner_id or field.kind != kind:
                    continue
                if fleet.distance_to(field.x, field.y) <= minefield_radius(
                    field.num_mines, field.kind
                ):
                    target = field
                    break
            if target is not None:
                target.num_mines += rate
            else:
                game.add_minefield(
                    Minefield(
                        id=game.allocate_minefield_id(),
                        owner_id=fleet.owner_id,
                        x=fleet.x,
                        y=fleet.y,
                        num_mines=rate,
                        kind=kind,
                    )
                )


def _fleet_sweep_power(game: GameState, fleet: Fleet) -> int:
    """Mines this fleet clears per turn (beam weapons only)."""
    total = 0
    for ship in fleet.ships:
        design = game.ship_designs.get(ship.design_id)
        if design is None:
            continue
        total += sum(b.attack for b in design.batteries() if b.kind == "beam")
    return int(total * rules.MINE_SWEEP_PER_BEAM)


def process_mine_sweeping(game: GameState) -> None:
    """Stationary armed fleets sweep hostile fields they are sitting in.

    Beams shoot mines; torpedoes and bombs cannot. Swept fields shrink and
    disappear when empty, and both players hear about it.
    """
    for fleet in game.fleets:
        if fleet.is_moving():
            continue
        power = _fleet_sweep_power(game, fleet)
        if power <= 0:
            continue
        for field in game.minefields:
            if not _hostile_field(game, field, fleet.owner_id):
                continue
            radius = minefield_radius(field.num_mines, field.kind)
            if fleet.distance_to(field.x, field.y) > radius:
                continue
            swept = min(field.num_mines, power)
            field.num_mines -= swept
            text = (
                f"{fleet.name} swept {swept} mines from a "
                f"{field.kind.replace('_', ' ')} field at "
                f"({field.x:.0f}, {field.y:.0f})."
            )
            for owner in (fleet.owner_id, field.owner_id):
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="mine_sweep",
                        text=text,
                        player_id=owner,
                        x=field.x,
                        y=field.y,
                    )
                )
            break  # a fleet sweeps one field per turn

    game.minefields = [m for m in game.minefields if m.num_mines > 0]


def detonate_minefields(game: GameState, player_id: int) -> int:
    """Blow up a Space Demolition player's own detonatable fields.

    Every fleet inside a blown field takes ``rules.DETONATION_DAMAGE``
    (the owner's own fleets included — the mines cannot tell friend from
    foe once triggered). Returns the number of fields detonated.
    """
    blown = 0
    for field in list(game.minefields):
        if field.owner_id != player_id:
            continue
        if not mine_rules(field.kind)["detonatable"]:
            continue
        radius = minefield_radius(field.num_mines, field.kind)
        blown += 1
        for fleet in list(game.fleets):
            if fleet.distance_to(field.x, field.y) > radius:
                continue
            destroyed = _damage_fleet(game, fleet, rules.DETONATION_DAMAGE)
            text = (
                f"{fleet.name} was caught in a mine field detonation at "
                f"({field.x:.0f}, {field.y:.0f}): {destroyed} ship(s) lost."
            )
            for owner in {fleet.owner_id, player_id}:
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="mine_detonation",
                        text=text,
                        player_id=owner,
                        x=field.x,
                        y=field.y,
                    )
                )
            if not fleet.ships:
                game.remove_fleet(fleet.id)
        game.minefields.remove(field)
    return blown


def process_mine_decay(game: GameState) -> None:
    """Every field loses mines to decay; empty fields disappear."""
    for field in game.minefields:
        field.num_mines -= mine_rules(field.kind)["decay"]
    game.minefields = [m for m in game.minefields if m.num_mines > 0]
