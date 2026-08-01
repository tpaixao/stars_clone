"""Wormhole traversal and drift (M8).

Wormholes are unowned linked pairs scattered through the galaxy. A fleet
that finishes its movement within ``rules.WORMHOLE_ENTRY_RADIUS`` of a
mouth is thrown out of its partner, its remaining route cleared (you
arrive somewhere else entirely — the old waypoints no longer mean
anything). The jump is free: no fuel, no turn cost beyond the travel that
brought you there.

Unstable mouths wander a little each turn, so a shortcut you charted last
year may not be where you left it. All drift comes from ``game.rng``.
"""

from __future__ import annotations

from typing import List, Optional

from ..models.events import GameEvent
from ..models.wormhole import Wormhole
from . import rules
from .game import GameState


def wormhole_at(game: GameState, x: float, y: float) -> Optional[Wormhole]:
    """The wormhole mouth a fleet at this point would fall into, if any."""
    for hole in game.wormholes:
        if hole.distance_to(x, y) <= rules.WORMHOLE_ENTRY_RADIUS:
            return hole
    return None


def _partner(game: GameState, hole: Wormhole) -> Optional[Wormhole]:
    return next((h for h in game.wormholes if h.id == hole.partner_id), None)


def process_wormhole_transits(game: GameState, moved: List[int]) -> None:
    """Throw fleets that ended their move on a mouth out of its partner.

    ``moved`` is the ids of fleets that actually travelled this turn, so a
    fleet parked on a wormhole is not flung back and forth every turn.
    """
    for fleet in list(game.fleets):
        if fleet.id not in moved:
            continue
        hole = wormhole_at(game, fleet.x, fleet.y)
        if hole is None:
            continue
        exit_hole = _partner(game, hole)
        if exit_hole is None:
            continue
        fleet.x, fleet.y = exit_hole.x, exit_hole.y
        # Whatever the fleet was heading for is on the far side of the
        # galaxy now; the player re-plots from where they came out.
        fleet.waypoints.clear()
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="wormhole_transit",
                text=(
                    f"{fleet.name} was swept through a wormhole and came out "
                    f"at ({exit_hole.x:.0f}, {exit_hole.y:.0f})."
                ),
                player_id=fleet.owner_id,
                x=exit_hole.x,
                y=exit_hole.y,
            )
        )


def _clear_of_planets(game: GameState, x: float, y: float) -> bool:
    """Whether a mouth at this point keeps its distance from every planet."""
    return all(
        p.distance_to(x, y) >= rules.WORMHOLE_MIN_PLANET_DISTANCE
        for p in game.galaxy.planets
    )


def process_wormhole_drift(game: GameState) -> None:
    """Unstable mouths wander; stable ones stay put.

    A drift step that would put a mouth on a planet's doorstep is
    refused — a wormhole parked in orbit would swallow every fleet that
    ever arrived there.
    """
    for hole in game.wormholes:
        if hole.stability != "unstable":
            continue
        drift = rules.WORMHOLE_DRIFT
        # Both randoms are always drawn, so the rng stream (and therefore
        # determinism) does not depend on whether the step is accepted.
        dx = game.rng.uniform(-drift, drift)
        dy = game.rng.uniform(-drift, drift)
        new_x = min(game.galaxy.width, max(0.0, hole.x + dx))
        new_y = min(game.galaxy.height, max(0.0, hole.y + dy))
        if _clear_of_planets(game, new_x, new_y):
            hole.x, hole.y = new_x, new_y


def generate_wormholes(game: GameState, pairs: int) -> None:
    """Scatter linked wormhole pairs across an empty galaxy.

    Mouths sit in deep space, clear of every planet (a mouth in orbit
    would swallow every fleet that ever arrived there), and far enough
    apart that a pair is a real shortcut rather than a hop next door.
    """
    width, height = game.galaxy.width, game.galaxy.height
    min_separation = min(width, height) / 2

    def clear_spot() -> Optional[tuple]:
        for _attempt in range(50):
            x = game.rng.uniform(10, width - 10)
            y = game.rng.uniform(10, height - 10)
            if _clear_of_planets(game, x, y):
                return x, y
        return None

    def far_spot(ax: float, ay: float) -> Optional[tuple]:
        """The far mouth: as distant as we can manage.

        A central first mouth can make "half a galaxy away" unreachable by
        random sampling, so the best candidate found wins rather than the
        pair being dropped on the floor.
        """
        best = None
        best_distance = -1.0
        for _attempt in range(50):
            x = game.rng.uniform(10, width - 10)
            y = game.rng.uniform(10, height - 10)
            if not _clear_of_planets(game, x, y):
                continue
            distance = ((ax - x) ** 2 + (ay - y) ** 2) ** 0.5
            if distance >= min_separation:
                return x, y
            if distance > best_distance:
                best, best_distance = (x, y), distance
        return best

    for _ in range(pairs):
        first = clear_spot()
        if first is None:
            continue  # crowded galaxy: no room for a mouth
        ax, ay = first
        second = far_spot(ax, ay)
        if second is None:
            continue
        bx, by = second
        first_id = game.allocate_wormhole_id()
        second_id = game.allocate_wormhole_id()
        stability = (
            "unstable"
            if game.rng.random() < rules.WORMHOLE_UNSTABLE_CHANCE
            else "stable"
        )
        game.wormholes.append(
            Wormhole(
                id=first_id, partner_id=second_id, x=ax, y=ay, stability=stability
            )
        )
        game.wormholes.append(
            Wormhole(
                id=second_id, partner_id=first_id, x=bx, y=by, stability=stability
            )
        )
