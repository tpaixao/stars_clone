"""Planetary warfare: coverage-based defenses, bombing, ground invasion.

M6 replaces the MVP's attack-based bombardment: only ships carrying bombs
can hurt a planet, and planetary defenses stop a *coverage* fraction of
everything incoming. The defense type is tech-gated — a planet always uses
the best type its owner's tech allows (see ``rules.DEFENSE_TYPES``).

Bombing (each turn a bomber fleet orbits an undefended enemy planet):
- population killed = max(pop * kill%, min kill) * (1 - coverage), plus
  the smart-bomb channel at halved coverage;
- installations (defenses/mines/factories) destroyed = bombs'
  installation rating * (1 - coverage), spread across the three kinds.

Invasion (an ``InvadeOrder`` or ``invade`` waypoint task drops colonists):
- defenses kill ``coverage * INVASION_DEFENSE_FACTOR`` of the drop;
- survivors trade against defenders at ``GROUND_DEFENSE_RATIO``
  (defenders count for more — attacking is expensive);
- a successful capture keeps ``INVASION_INSTALLATION_SURVIVAL`` of the
  mines/factories, zero defenses; a starbase blocks invasion entirely.
"""

from __future__ import annotations

from typing import Optional

from ..models.events import GameEvent
from ..models.fleet import Fleet
from ..models.galaxy import Planet
from ..models.player import Player
from . import rules, shipyard
from .game import GameState


def best_defense_type(player: Optional[Player]):
    """(name, unit coverage) of the best defense type the player's tech allows."""
    best = rules.DEFENSE_TYPES[0]
    if player is None:
        return best
    for entry in rules.DEFENSE_TYPES:
        if shipyard.meets_tech(player, entry[2]):
            best = entry
    return best


def defense_coverage(player: Optional[Player], defenses: int) -> float:
    """Fraction of incoming ordnance the planet's defenses stop (0..~0.95)."""
    if defenses <= 0:
        return 0.0
    _name, unit, _tech = best_defense_type(player)
    return 1.0 - (1.0 - unit) ** min(defenses, rules.MAX_DEFENSES)


def _fleet_bombs(game: GameState, fleet: Fleet):
    """(kill_pct, smart_pct, min_kill, installations) across a fleet."""
    kill = smart = 0.0
    min_kill = installations = 0
    for ship in fleet.ships:
        design = game.ship_designs.get(ship.design_id)
        if design is None:
            continue
        kill += design.bomb_kill_pct
        smart += design.bomb_smart_pct
        min_kill += design.bomb_min_kill
        installations += design.bomb_installations
    return kill, smart, min_kill, installations


def _destroy_installations(planet: Planet, count: int) -> None:
    """Spread destroyed installations across defenses, mines, factories."""
    for _ in range(count):
        # Hit whichever kind the planet has most of (defenses win ties:
        # bombing suppresses the guns first).
        kinds = (
            ("defenses", planet.defenses),
            ("mines", planet.mines),
            ("factories", planet.factories),
        )
        attr, have = max(kinds, key=lambda kv: kv[1])
        if have <= 0:
            break
        setattr(planet, attr, have - 1)


def process_bombing(game: GameState) -> None:
    """Bomber fleets bomb undefended enemy planets they orbit."""
    for planet in game.galaxy.planets:
        if planet.owner_id is None or planet.population <= 0:
            continue
        if planet.starbase is not None:
            # The starbase shields the planet; it must fall in orbital
            # combat before bombing can begin.
            continue

        orbiting = [
            f
            for f in game.fleets
            if f.distance_to(planet.x, planet.y) <= 0.1
        ]
        defenders_armed = any(
            game.ship_designs.get(s.design_id)
            and game.ship_designs[s.design_id].attack > 0
            and s.damage < game.ship_designs[s.design_id].armor
            for f in orbiting
            if f.owner_id == planet.owner_id
            for s in f.ships
        )
        if defenders_armed:
            continue

        # Only fleets whose owner considers the planet's owner an enemy bomb.
        kill_pct = smart_pct = 0.0
        min_kill = installations = 0
        for fleet in orbiting:
            if fleet.owner_id == planet.owner_id:
                continue
            owner = game.get_player(fleet.owner_id)
            if owner is not None and owner.relation_to(planet.owner_id) != "enemy":
                continue
            k, s, m, i = _fleet_bombs(game, fleet)
            kill_pct += k
            smart_pct += s
            min_kill += m
            installations += i
        if kill_pct <= 0 and smart_pct <= 0 and min_kill <= 0 and installations <= 0:
            continue

        defender = game.get_player(planet.owner_id)
        coverage = defense_coverage(defender, planet.defenses)
        smart_coverage = coverage * rules.SMART_BOMB_COVERAGE_FACTOR

        killed = int(
            max(planet.population * kill_pct, min_kill) * (1.0 - coverage)
        )
        killed += int(planet.population * smart_pct * (1.0 - smart_coverage))
        destroyed = int(installations * (1.0 - coverage))
        if killed <= 0 and destroyed <= 0:
            continue

        former_owner = planet.owner_id
        planet.population = max(0, planet.population - killed)
        _destroy_installations(planet, destroyed)

        if planet.population <= 0:
            planet.owner_id = None
            planet.mines //= 2
            planet.factories //= 2
            planet.defenses //= 2
            planet.production_queue = []
            text = f"{planet.name} has been bombed into extinction."
        else:
            text = (
                f"Bombing of {planet.name} killed {killed:,} colonists"
                + (f" and destroyed {destroyed} installations" if destroyed else "")
                + "."
            )

        for player in game.players:
            if player.id == former_owner or any(
                f.owner_id == player.id
                and f.distance_to(planet.x, planet.y) <= 0.1
                for f in game.fleets
            ):
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="bombardment",
                        text=text,
                        player_id=player.id,
                        x=planet.x,
                        y=planet.y,
                    )
                )


def resolve_invasion(
    game: GameState, planet: Planet, attacker_id: int, colonists: int
) -> str:
    """Run the ground battle for a colonist drop. Returns the result text.

    The caller has already removed the colonists from the fleet and
    validated the drop (enemy planet, no starbase, troops available).
    """
    attacker = game.get_player(attacker_id)
    defender = game.get_player(planet.owner_id)
    coverage = defense_coverage(defender, planet.defenses)

    survivors = int(colonists * (1.0 - coverage * rules.INVASION_DEFENSE_FACTOR))
    defense_strength = int(planet.population * rules.GROUND_DEFENSE_RATIO)

    if survivors > defense_strength:
        # Capture: remaining troops settle the planet.
        remaining = survivors - defense_strength
        planet.population = max(1, remaining)
        planet.owner_id = attacker_id
        planet.mines = int(planet.mines * rules.INVASION_INSTALLATION_SURVIVAL)
        planet.factories = int(
            planet.factories * rules.INVASION_INSTALLATION_SURVIVAL
        )
        planet.defenses = 0
        planet.production_queue = []
        if attacker:
            attacker.known_planets.add(planet.id)
        text = (
            f"{attacker.name if attacker else attacker_id} captured "
            f"{planet.name} with {remaining:,} troops surviving."
        )
        result = f"Captured {planet.name}"
    else:
        # Repelled: the drop dies, taking defenders with it.
        defenders_killed = int(survivors / rules.GROUND_DEFENSE_RATIO)
        planet.population = max(0, planet.population - defenders_killed)
        text = (
            f"Invasion of {planet.name} was repelled: the garrison lost "
            f"{defenders_killed:,} colonists."
        )
        result = f"Invasion of {planet.name} repelled"
        if planet.population <= 0:
            planet.owner_id = None

    for player_id in {attacker_id, defender.id if defender else None}:
        if player_id is None:
            continue
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="invasion",
                text=text,
                player_id=player_id,
                x=planet.x,
                y=planet.y,
            )
        )
    return result
