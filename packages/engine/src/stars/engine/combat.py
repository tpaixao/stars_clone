"""Fleet combat, bombardment, and victory conditions.

MVP simplifications (documented, revisit post-MVP): every player is hostile
to every other, there is no fleeing, and after a battle the armed winner
destroys any unarmed survivors of the losing sides.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..models.events import GameEvent
from ..models.fleet import Fleet, Ship
from ..models.galaxy import Planet
from . import rules
from .game import GameState

LOCATION_TOLERANCE = 0.1


def _group_fleets_by_location(fleets: List[Fleet]) -> List[List[Fleet]]:
    """Cluster fleets that share a location (within tolerance).

    Deterministic: fleets are visited in list order and join the first
    matching cluster.
    """
    clusters: List[List[Fleet]] = []
    for fleet in fleets:
        for cluster in clusters:
            anchor = cluster[0]
            if fleet.distance_to(anchor.x, anchor.y) <= LOCATION_TOLERANCE:
                cluster.append(fleet)
                break
        else:
            clusters.append([fleet])
    return clusters


def _ship_remaining_hp(game: GameState, ship: Ship) -> int:
    design = game.ship_designs.get(ship.design_id)
    hp = design.hit_points if design else 1
    return max(0, hp - ship.damage)


def _ship_attack(game: GameState, ship: Ship) -> int:
    design = game.ship_designs.get(ship.design_id)
    return design.attack if design else 0


def _side_attack(game: GameState, ships: List[Ship]) -> int:
    return sum(_ship_attack(game, s) for s in ships if _ship_remaining_hp(game, s) > 0)


def _side_remaining_hp(game: GameState, ships: List[Ship]) -> int:
    return sum(_ship_remaining_hp(game, s) for s in ships)


def _apply_damage(game: GameState, ships: List[Ship], damage: int) -> None:
    """Pour a damage pool into ships, weakest (lowest remaining hp) first."""
    for ship in sorted(ships, key=lambda s: (_ship_remaining_hp(game, s), s.id)):
        if damage <= 0:
            break
        remaining = _ship_remaining_hp(game, ship)
        if remaining <= 0:
            continue
        dealt = min(damage, remaining)
        ship.damage += dealt
        damage -= dealt


def _resolve_battle(game: GameState, cluster: List[Fleet]) -> None:
    """Fight a battle between all hostile fleets at one location."""
    x, y = cluster[0].x, cluster[0].y

    # Sides keyed by owner, in deterministic (owner id) order
    sides: Dict[int, List[Ship]] = {}
    for fleet in cluster:
        sides.setdefault(fleet.owner_id, []).extend(fleet.ships)
    owner_ids = sorted(sides.keys())

    for _ in range(rules.COMBAT_MAX_ROUNDS):
        armed = [o for o in owner_ids if _side_attack(game, sides[o]) > 0]
        if len(armed) <= 1:
            break

        # Compute all damage pools first (simultaneous fire), then apply
        variance = rules.COMBAT_DAMAGE_VARIANCE
        volleys: List[Tuple[int, int]] = []  # (target_owner, damage)
        for owner in owner_ids:
            attack = _side_attack(game, sides[owner])
            if attack <= 0:
                continue
            # Target the opposing side with the highest remaining hp
            enemies = [o for o in owner_ids if o != owner and _side_remaining_hp(game, sides[o]) > 0]
            if not enemies:
                continue
            target = max(enemies, key=lambda o: (_side_remaining_hp(game, sides[o]), o))
            damage = int(attack * game.rng.uniform(1 - variance, 1 + variance))
            volleys.append((target, damage))

        for target, damage in volleys:
            _apply_damage(game, sides[target], damage)

    # Survivors: sides that still have armed ships
    armed_survivors = [o for o in owner_ids if _side_attack(game, sides[o]) > 0]
    if len(armed_survivors) == 1:
        # The winner destroys unarmed survivors of all other sides
        winner = armed_survivors[0]
        for owner in owner_ids:
            if owner == winner:
                continue
            for ship in sides[owner]:
                remaining = _ship_remaining_hp(game, ship)
                if remaining > 0:
                    ship.damage += remaining

    # Remove destroyed ships and empty fleets; tally losses for events
    losses: Dict[int, int] = {o: 0 for o in owner_ids}
    for fleet in cluster:
        destroyed = [s for s in fleet.ships if _ship_remaining_hp(game, s) <= 0]
        losses[fleet.owner_id] += len(destroyed)
        fleet.ships = [s for s in fleet.ships if _ship_remaining_hp(game, s) > 0]
        if not fleet.ships:
            game.remove_fleet(fleet.id)

    summary = ", ".join(
        f"{game.get_player(o).name if game.get_player(o) else o} lost {losses[o]} ship(s)"
        for o in owner_ids
    )
    for owner in owner_ids:
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="combat",
                text=f"Battle at ({x:.0f}, {y:.0f}): {summary}.",
                player_id=owner,
                x=x,
                y=y,
            )
        )


def process_combat(game: GameState) -> None:
    """Resolve battles wherever fleets of different owners share a location."""
    for cluster in _group_fleets_by_location(list(game.fleets)):
        owners = {f.owner_id for f in cluster}
        if len(owners) >= 2:
            _resolve_battle(game, cluster)


def process_bombardment(game: GameState) -> None:
    """Armed fleets bombard undefended enemy planets they orbit."""
    for planet in game.galaxy.planets:
        if planet.owner_id is None or planet.population <= 0:
            continue

        orbiting = [
            f
            for f in game.fleets
            if f.distance_to(planet.x, planet.y) <= LOCATION_TOLERANCE
        ]
        defenders_armed = any(
            _side_attack(game, f.ships) > 0
            for f in orbiting
            if f.owner_id == planet.owner_id
        )
        if defenders_armed:
            continue

        hostile_attack = sum(
            _side_attack(game, f.ships)
            for f in orbiting
            if f.owner_id != planet.owner_id
        )
        if hostile_attack <= 0:
            continue

        killed = int(
            hostile_attack
            * rules.BOMBARDMENT_KILL_FACTOR
            / (1 + rules.DEFENSE_MITIGATION * planet.defenses)
        )
        if killed <= 0:
            continue
        former_owner = planet.owner_id
        planet.population = max(0, planet.population - killed)

        if planet.population <= 0:
            planet.owner_id = None
            planet.mines //= 2
            planet.factories //= 2
            planet.defenses //= 2
            planet.production_queue = []
            text = f"{planet.name} has been bombed into extinction."
        else:
            text = f"Bombardment of {planet.name} killed {killed:,} colonists."

        for player in game.players:
            if player.id == former_owner or any(
                f.owner_id == player.id and f.distance_to(planet.x, planet.y) <= LOCATION_TOLERANCE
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


def check_victory(game: GameState) -> None:
    """Update eliminations and finish the game when someone has won."""
    if game.status == "finished":
        return

    for player in game.players:
        if player.eliminated:
            continue
        owns_planet = any(
            p.owner_id == player.id for p in game.galaxy.planets
        )
        if owns_planet:
            continue
        has_loaded_colonizer = any(
            game.ship_designs.get(s.design_id)
            and game.ship_designs[s.design_id].is_colonizer
            and s.cargo_colonists > 0
            for f in game.fleets
            if f.owner_id == player.id
            for s in f.ships
        )
        if not has_loaded_colonizer:
            player.eliminated = True
            game.events.append(
                GameEvent(
                    turn=game.turn,
                    kind="elimination",
                    text=f"{player.name} has been eliminated.",
                    player_id=None,
                )
            )

    survivors = [p for p in game.players if not p.eliminated]
    winner = None
    if len(survivors) == 1:
        winner = survivors[0]
    else:
        total_planets = len(game.galaxy.planets)
        for player in survivors:
            owned = sum(1 for p in game.galaxy.planets if p.owner_id == player.id)
            if total_planets > 0 and owned / total_planets >= rules.VICTORY_PLANET_FRACTION:
                winner = player
                break

    if winner is not None:
        game.status = "finished"
        game.winner_id = winner.id
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="victory",
                text=f"{winner.name} has won the game!",
                player_id=None,
            )
        )
