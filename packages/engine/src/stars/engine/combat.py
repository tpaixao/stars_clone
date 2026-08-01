"""Fleet combat, bombardment, and victory conditions.

MVP simplifications (documented, revisit post-MVP): every player is hostile
to every other, there is no fleeing, and after a battle the armed winner
destroys any unarmed survivors of the losing sides.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ..models.events import GameEvent
from ..models.fleet import Fleet, Ship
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


def _design(game: GameState, ship: Ship):
    return game.ship_designs.get(ship.design_id)


def _ship_armor_remaining(game: GameState, ship: Ship) -> int:
    """Permanent hit points left. ship.damage counts ARMOR damage only."""
    design = _design(game, ship)
    armor = design.armor if design else 1
    return max(0, armor - ship.damage)


def _ship_attack(game: GameState, ship: Ship) -> int:
    design = _design(game, ship)
    return design.attack if design else 0


def _side_attack(game: GameState, ships: List[Ship]) -> int:
    return sum(
        _ship_attack(game, s) for s in ships if _ship_armor_remaining(game, s) > 0
    )


def _side_remaining_hp(
    game: GameState, ships: List[Ship], shields: Dict[int, int]
) -> int:
    return sum(
        _ship_armor_remaining(game, s) + shields.get(s.id, 0)
        for s in ships
        if _ship_armor_remaining(game, s) > 0
    )


def _alive(game: GameState, ships: List[Ship]) -> List[Ship]:
    return [s for s in ships if _ship_armor_remaining(game, s) > 0]


def _apply_damage(
    game: GameState,
    ships: List[Ship],
    damage: int,
    shields: Dict[int, int],
    pierce_shields: bool = False,
) -> None:
    """Pour a damage pool into ships, weakest first.

    Normally a ship's remaining shields absorb damage before its armor;
    with ``pierce_shields`` the pool goes straight to armor (torpedoes).
    """
    order = sorted(
        ships,
        key=lambda s: (
            _ship_armor_remaining(game, s) + shields.get(s.id, 0),
            s.id,
        ),
    )
    for ship in order:
        if damage <= 0:
            break
        armor_left = _ship_armor_remaining(game, ship)
        if armor_left <= 0:
            continue
        if not pierce_shields:
            shield_left = shields.get(ship.id, 0)
            absorbed = min(damage, shield_left)
            shields[ship.id] = shield_left - absorbed
            damage -= absorbed
            if damage <= 0:
                break
        dealt = min(damage, armor_left)
        ship.damage += dealt
        damage -= dealt


def _torpedo_accuracy(
    game: GameState, attackers: List[Ship], defenders: List[Ship]
) -> float:
    """Side-level torpedo accuracy after the computer-vs-jammer duel."""
    base = max(
        (
            _design(game, s).torpedo_accuracy
            for s in attackers
            if _design(game, s) and _design(game, s).torpedo_attack > 0
        ),
        default=0.0,
    )
    if base <= 0:
        return 0.0
    computer = max(
        (_design(game, s).computer_bonus for s in attackers if _design(game, s)),
        default=0.0,
    )
    jammer = max(
        (_design(game, s).jammer_penalty for s in defenders if _design(game, s)),
        default=0.0,
    )
    return max(
        rules.TORPEDO_ACCURACY_MIN,
        min(rules.TORPEDO_ACCURACY_MAX, base + computer - jammer),
    )


def _register_battle_scans(game: GameState, sides: Dict[int, List[Ship]]) -> None:
    """Battle-scan rule: combat reveals every participating design's full
    stats to every participant (fog of war, D3)."""
    design_ids = {
        s.design_id
        for ships in sides.values()
        for s in ships
        if s.design_id in game.ship_designs
    }
    for owner in sides:
        player = game.get_player(owner)
        if player:
            player.known_enemy_designs |= design_ids


def _resolve_battle(game: GameState, cluster: List[Fleet]) -> None:
    """Fight a battle between all hostile fleets at one location.

    Beams vs torpedoes: torpedoes alone fire during the opening standoff
    rounds and split their damage half-vs-shields / half-straight-to-armor
    at side-level accuracy (best torpedo base + own computers - enemy
    jammers); beams join after the standoff and grind shields down first.
    Shields fully regenerate after the battle; armor damage persists.
    """
    x, y = cluster[0].x, cluster[0].y

    # Sides keyed by owner, in deterministic (owner id) order
    sides: Dict[int, List[Ship]] = {}
    for fleet in cluster:
        sides.setdefault(fleet.owner_id, []).extend(fleet.ships)
    owner_ids = sorted(sides.keys())

    _register_battle_scans(game, sides)

    # Per-battle shield state, reset (full) at the start of every battle
    shields: Dict[int, int] = {}
    for ships in sides.values():
        for ship in ships:
            design = _design(game, ship)
            shields[ship.id] = design.shields if design else 0

    variance = rules.COMBAT_DAMAGE_VARIANCE
    for round_index in range(rules.COMBAT_MAX_ROUNDS):
        armed = [o for o in owner_ids if _side_attack(game, sides[o]) > 0]
        if len(armed) <= 1:
            break
        beams_engaged = round_index >= rules.COMBAT_STANDOFF_ROUNDS

        # Compute all volleys first (simultaneous fire), then apply.
        # Volley: (target_owner, beam_damage, torpedo_damage)
        volleys: List[Tuple[int, int, int]] = []
        for owner in owner_ids:
            alive = _alive(game, sides[owner])
            beam_attack = sum(
                _design(game, s).beam_attack for s in alive if _design(game, s)
            )
            torpedo_attack = sum(
                _design(game, s).torpedo_attack for s in alive if _design(game, s)
            )
            if beam_attack <= 0 and torpedo_attack <= 0:
                continue
            # Target the opposing side with the highest remaining hp
            enemies = [
                o
                for o in owner_ids
                if o != owner and _side_remaining_hp(game, sides[o], shields) > 0
            ]
            if not enemies:
                continue
            target = max(
                enemies, key=lambda o: (_side_remaining_hp(game, sides[o], shields), o)
            )

            beam_damage = 0
            if beams_engaged and beam_attack > 0:
                beam_damage = int(
                    beam_attack * game.rng.uniform(1 - variance, 1 + variance)
                )
            torpedo_damage = 0
            if torpedo_attack > 0:
                accuracy = _torpedo_accuracy(game, alive, _alive(game, sides[target]))
                torpedo_damage = int(
                    torpedo_attack
                    * accuracy
                    * game.rng.uniform(1 - variance, 1 + variance)
                )
            if beam_damage > 0 or torpedo_damage > 0:
                volleys.append((target, beam_damage, torpedo_damage))

        for target, beam_damage, torpedo_damage in volleys:
            if torpedo_damage > 0:
                # Torpedoes pierce: half straight to armor, the rest
                # behaves like beam damage (shields absorb first)
                pierce = int(torpedo_damage * rules.TORPEDO_PIERCE_FRACTION)
                _apply_damage(
                    game, sides[target], pierce, shields, pierce_shields=True
                )
                _apply_damage(game, sides[target], torpedo_damage - pierce, shields)
            if beam_damage > 0:
                _apply_damage(game, sides[target], beam_damage, shields)

    # Survivors: sides that still have armed ships
    armed_survivors = [o for o in owner_ids if _side_attack(game, sides[o]) > 0]
    if len(armed_survivors) == 1:
        # The winner destroys unarmed survivors of all other sides
        winner = armed_survivors[0]
        for owner in owner_ids:
            if owner == winner:
                continue
            for ship in sides[owner]:
                remaining = _ship_armor_remaining(game, ship)
                if remaining > 0:
                    ship.damage += remaining

    # Remove destroyed ships and empty fleets; tally losses for events
    losses: Dict[int, int] = {o: 0 for o in owner_ids}
    for fleet in cluster:
        destroyed = [s for s in fleet.ships if _ship_armor_remaining(game, s) <= 0]
        losses[fleet.owner_id] += len(destroyed)
        fleet.ships = [s for s in fleet.ships if _ship_armor_remaining(game, s) > 0]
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
    """Resolve battles wherever fleets of different owners share a location.

    A planet's starbase joins the battle on its owner's side as an
    immobile participant (wrapped in an ephemeral fleet holding the actual
    starbase Ship, so damage sticks). A destroyed starbase is removed from
    its planet after the fighting.
    """
    participants = list(game.fleets)
    starbase_planets = []
    for planet in game.galaxy.planets:
        if planet.starbase is not None and planet.owner_id is not None:
            participants.append(
                Fleet(
                    id=-planet.id - 1,  # ephemeral, never in game.fleets
                    name=f"{planet.name} starbase",
                    owner_id=planet.owner_id,
                    x=planet.x,
                    y=planet.y,
                    ships=[planet.starbase],
                )
            )
            starbase_planets.append(planet)

    for cluster in _group_fleets_by_location(participants):
        owners = {f.owner_id for f in cluster}
        if len(owners) >= 2:
            _resolve_battle(game, cluster)

    for planet in starbase_planets:
        if (
            planet.starbase is not None
            and _ship_armor_remaining(game, planet.starbase) <= 0
        ):
            design = game.ship_designs.get(planet.starbase.design_id)
            name = design.name if design else "starbase"
            planet.starbase = None
            game.events.append(
                GameEvent(
                    turn=game.turn,
                    kind="combat",
                    text=f"The {name} starbase over {planet.name} was destroyed.",
                    player_id=planet.owner_id,
                    x=planet.x,
                    y=planet.y,
                )
            )


def process_bombardment(game: GameState) -> None:
    """Armed fleets bombard undefended enemy planets they orbit."""
    for planet in game.galaxy.planets:
        if planet.owner_id is None or planet.population <= 0:
            continue
        if planet.starbase is not None:
            # The starbase shields the planet; it must fall in orbital
            # combat before bombardment can begin.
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
