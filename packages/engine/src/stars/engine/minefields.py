"""Minefield laying, decay, and fleet strikes.

A minefield is a circular cloud whose radius grows with its mine count. A
fleet that crosses an *enemy* field above ``MINE_SAFE_WARP`` risks a strike
that damages its ships and halts its route. Mines shrink only by natural
decay for now (no active sweeping — documented MVP simplification).

All randomness comes from ``game.rng`` so turn processing stays deterministic.
"""

from __future__ import annotations

import math
from typing import List, Tuple

from ..models.events import GameEvent
from ..models.fleet import Fleet
from ..models.minefield import Minefield
from . import combat, rules
from .game import GameState

# A move segment recorded during the movement phase.
MoveSegment = Tuple[Fleet, float, float, float, float, int]


def minefield_radius(num_mines: int) -> float:
    """Radius in light-years of a field with the given mine count."""
    return math.sqrt(max(0, num_mines)) * rules.MINE_RADIUS_PER_SQRT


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


def process_mine_strikes(game: GameState, segments: List[MoveSegment]) -> None:
    """Roll mine strikes for fleets that crossed enemy fields this turn."""
    struck: set = set()  # fleets already halted by a strike this turn
    for fleet, x0, y0, x1, y1, warp in segments:
        if warp <= rules.MINE_SAFE_WARP:
            continue
        if fleet.id in struck:
            continue  # a struck fleet stops; its later stretches never happen
        if game.get_fleet(fleet.id) is None:  # already gone (e.g. colonized)
            continue
        for field in game.minefields:
            if field.owner_id == fleet.owner_id:
                continue
            # Mines are keyed to the layer's IFF: fleets of players the
            # field's owner calls a friend cross safely.
            field_owner = game.get_player(field.owner_id)
            if field_owner and field_owner.relation_to(fleet.owner_id) == "friend":
                continue
            radius = minefield_radius(field.num_mines)
            overlap = _segment_overlap_ly(x0, y0, x1, y1, field.x, field.y, radius)
            if overlap <= 0:
                continue
            # Independent per-LY rolls, compounded over the crossed stretch.
            chance = 1.0 - (1.0 - rules.MINE_HIT_CHANCE_PER_LY) ** overlap
            if game.rng.random() >= chance:
                continue

            # Strike: damage the fleet's armor (mines pierce shields), halt it,
            # and erode the field.
            combat._apply_damage(
                game, fleet.ships, rules.MINE_HIT_DAMAGE, {}, pierce_shields=True
            )
            destroyed = [
                s for s in fleet.ships if combat._ship_armor_remaining(game, s) <= 0
            ]
            fleet.ships = [
                s for s in fleet.ships if combat._ship_armor_remaining(game, s) > 0
            ]
            fleet.waypoints.clear()
            field.num_mines = max(0, field.num_mines - rules.MINE_STRIKE_LOSS)

            text = (
                f"{fleet.name} hit a mine field at ({field.x:.0f}, {field.y:.0f}): "
                f"{len(destroyed)} ship(s) lost."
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
    """Total mines this fleet deposits per turn."""
    return sum(
        d.mine_laying
        for s in fleet.ships
        for d in [game.ship_designs.get(s.design_id)]
        if d is not None
    )


def process_mine_laying(game: GameState) -> None:
    """Stationary laying fleets deposit mines into a new or existing field."""
    for fleet in list(game.fleets):
        if not fleet.laying_mines or fleet.is_moving():
            continue
        rate = _fleet_mine_laying(game, fleet)
        if rate <= 0:
            continue
        target = None
        for field in game.minefields:
            if field.owner_id != fleet.owner_id:
                continue
            if fleet.distance_to(field.x, field.y) <= minefield_radius(field.num_mines):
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
                )
            )


def process_mine_decay(game: GameState) -> None:
    """Every field loses mines to decay; empty fields disappear."""
    for field in game.minefields:
        field.num_mines -= rules.MINE_DECAY
    game.minefields = [m for m in game.minefields if m.num_mines > 0]
