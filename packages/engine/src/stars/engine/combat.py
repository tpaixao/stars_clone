"""Fleet combat, bombardment, and victory conditions.

M5 combat model (the "middle step" toward the original's 10x10 board):

- Ships fight as **design tokens** — the ships of one design within one
  fleet. Damage pours into a token's ships weakest-first.
- Tokens fire in **initiative** order (design initiative, highest first)
  and damage applies immediately, so high-initiative ships can silence
  return fire before it happens.
- The battle opens at ``rules.BATTLE_START_RANGE`` and the range closes by
  1 each round; a weapon battery fires only while the battle range is at or
  below its **range class** (range-3 torpedoes own the opening rounds).
- Each fleet fights per its **battle plan**: a target priority (which token
  class to shoot first) and a tactic — "disengage" withholds fire and
  escapes the battle at the end of round ``rules.DISENGAGE_ROUNDS``.
- **Relations** gate hostility: a battle involves two owners only if either
  considers the other an enemy (missing relation = enemy, the historical
  default). Friends' minefields/stargates are handled in their own modules.

Every battle appends a structured :class:`BattleRecord` to ``game.battles``
(tokens + per-round actions) — rich enough that a battle-VCR client is pure
UI work.

Remaining simplifications: torpedo accuracy is an expected-value multiplier
(no per-shot rolls) and there is no per-component battle damage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..models.battle import (
    BattleActionRecord,
    BattleRecord,
    BattleRoundRecord,
    BattleTokenRecord,
)
from ..models.events import GameEvent
from ..models.fleet import Fleet, Ship, ShipDesign
from . import rules, shipyard
from .game import GameState

LOCATION_TOLERANCE = 0.1


def hostile(game: GameState, owner_a: int, owner_b: int) -> bool:
    """Whether two owners fight: either considers the other an enemy."""
    if owner_a == owner_b:
        return False
    player_a = game.get_player(owner_a)
    player_b = game.get_player(owner_b)
    return (player_a is None or player_a.relation_to(owner_b) == "enemy") or (
        player_b is None or player_b.relation_to(owner_a) == "enemy"
    )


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


def _design(game: GameState, ship: Ship) -> Optional[ShipDesign]:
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


def _apply_damage(
    game: GameState,
    ships: List[Ship],
    damage: int,
    shields: Dict[int, int],
    pierce_shields: bool = False,
) -> Tuple[int, int, int]:
    """Pour a damage pool into ships, weakest first.

    Normally a ship's remaining shields absorb damage before its armor;
    with ``pierce_shields`` the pool goes straight to armor (torpedoes).
    Returns ``(shield_damage, armor_damage, ships_destroyed)`` for the
    battle log.
    """
    absorbed_total = 0
    dealt_total = 0
    destroyed = 0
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
            absorbed_total += absorbed
            if damage <= 0:
                break
        dealt = min(damage, armor_left)
        ship.damage += dealt
        damage -= dealt
        dealt_total += dealt
        if dealt >= armor_left:
            destroyed += 1
    return absorbed_total, dealt_total, destroyed


@dataclass
class _Token:
    """Runtime state of one design-token during a battle."""

    tid: int
    fleet: Fleet
    design: ShipDesign
    ships: List[Ship]
    record: BattleTokenRecord
    fled: bool = field(default=False)

    @property
    def owner_id(self) -> int:
        return self.fleet.owner_id

    def alive(self, game: GameState) -> List[Ship]:
        return [s for s in self.ships if _ship_armor_remaining(game, s) > 0]


def _token_remaining_hp(game: GameState, token: _Token, shields: Dict[int, int]) -> int:
    return sum(
        _ship_armor_remaining(game, s) + shields.get(s.id, 0)
        for s in token.alive(game)
    )


def _torpedo_accuracy(
    base: float, firer: ShipDesign, target: ShipDesign
) -> float:
    """Battery accuracy after the firer's computers vs the target's jammers."""
    return max(
        rules.TORPEDO_ACCURACY_MIN,
        min(
            rules.TORPEDO_ACCURACY_MAX,
            base + firer.computer_bonus - target.jammer_penalty,
        ),
    )


def _register_battle_scans(game: GameState, tokens: List[_Token]) -> None:
    """Battle-scan rule: combat reveals every participating design's full
    stats to every participant (fog of war, D3)."""
    design_ids = {t.design.id for t in tokens if t.design.id in game.ship_designs}
    for owner in {t.owner_id for t in tokens}:
        player = game.get_player(owner)
        if player:
            player.known_enemy_designs |= design_ids


def _choose_target(
    game: GameState,
    token: _Token,
    candidates: List[_Token],
    shields: Dict[int, int],
) -> Optional[_Token]:
    """Pick the token to shoot per the firer's battle-plan target priority.

    Tokens matching the plan's primary class come first; within a class the
    biggest gun (then the most remaining hp) is the most attractive target.
    """
    if not candidates:
        return None
    priority = token.fleet.battle_plan.primary_target

    def matches(candidate: _Token) -> bool:
        if priority == "armed":
            return candidate.design.attack > 0
        if priority == "unarmed":
            return candidate.design.attack == 0
        if priority == "starbase":
            return candidate.record.is_starbase
        return True  # "any"

    return min(
        candidates,
        key=lambda c: (
            not matches(c),
            -c.design.attack,
            -_token_remaining_hp(game, c, shields),
            c.tid,
        ),
    )


def _resolve_battle(game: GameState, cluster: List[Fleet]) -> None:
    """Fight one battle between the hostile fleets sharing a location."""
    x, y = cluster[0].x, cluster[0].y

    # Build design tokens per fleet, in deterministic (fleet order, design
    # id) order. Ephemeral starbase fleets have negative ids (see
    # process_combat); their token is flagged as a starbase.
    tokens: List[_Token] = []
    for fleet in cluster:
        by_design: Dict[int, List[Ship]] = {}
        for ship in fleet.ships:
            by_design.setdefault(ship.design_id, []).append(ship)
        for design_id in sorted(by_design):
            design = game.ship_designs.get(design_id) or ShipDesign(0, "unknown")
            tid = len(tokens) + 1
            tokens.append(
                _Token(
                    tid=tid,
                    fleet=fleet,
                    design=design,
                    ships=by_design[design_id],
                    record=BattleTokenRecord(
                        token_id=tid,
                        owner_id=fleet.owner_id,
                        fleet_id=fleet.id,
                        fleet_name=fleet.name,
                        design_id=design_id,
                        design_name=design.name,
                        initiative=design.initiative,
                        is_starbase=shipyard.is_starbase_design(design),
                        count_start=len(by_design[design_id]),
                    ),
                )
            )

    _register_battle_scans(game, tokens)

    # Per-battle shield state, reset (full) at the start of every battle
    shields: Dict[int, int] = {}
    for token in tokens:
        for ship in token.ships:
            shields[ship.id] = token.design.shields

    planet_id = next(
        (
            p.id
            for p in game.galaxy.planets
            if abs(p.x - x) <= LOCATION_TOLERANCE and abs(p.y - y) <= LOCATION_TOLERANCE
        ),
        None,
    )
    record = BattleRecord(
        id=len(game.battles) + 1,
        turn=game.turn,
        x=x,
        y=y,
        planet_id=planet_id,
        tokens=[t.record for t in tokens],
    )

    variance = rules.COMBAT_DAMAGE_VARIANCE

    def battle_live() -> bool:
        """Someone still present can shoot someone hostile."""
        active = [t for t in tokens if not t.fled and t.alive(game)]
        return any(
            t.design.attack > 0 and hostile(game, t.owner_id, u.owner_id)
            for t in active
            for u in active
        )

    for round_index in range(rules.COMBAT_MAX_ROUNDS):
        if not battle_live():
            break
        range_now = max(0, rules.BATTLE_START_RANGE - round_index)
        round_record = BattleRoundRecord(round=round_index + 1, range=range_now)

        # Fire in initiative order; damage applies immediately, so a dead
        # token never gets its shot off.
        firing_order = sorted(
            tokens,
            key=lambda t: (-t.design.initiative, t.owner_id, t.fleet.id, t.tid),
        )
        for token in firing_order:
            if token.fled or not token.alive(game):
                continue
            if token.fleet.battle_plan.tactic == "disengage":
                continue  # running for it: withholds fire
            firing = [b for b in token.design.batteries() if range_now <= b.range]
            if not firing:
                continue
            candidates = [
                t
                for t in tokens
                if not t.fled
                and t.alive(game)
                and hostile(game, token.owner_id, t.owner_id)
            ]
            target = _choose_target(game, token, candidates, shields)
            if target is None:
                continue
            count = len(token.alive(game))
            for battery in firing:
                attack_total = battery.attack * count
                if attack_total <= 0:
                    continue
                roll = game.rng.uniform(1 - variance, 1 + variance)
                if battery.kind == "torpedo":
                    accuracy = _torpedo_accuracy(
                        battery.accuracy, token.design, target.design
                    )
                    damage = int(attack_total * accuracy * roll)
                    pierce = int(damage * rules.TORPEDO_PIERCE_FRACTION)
                    s1, a1, d1 = _apply_damage(
                        game, target.ships, pierce, shields, pierce_shields=True
                    )
                    s2, a2, d2 = _apply_damage(
                        game, target.ships, damage - pierce, shields
                    )
                    shield_damage, armor_damage, destroyed = s1 + s2, a1 + a2, d1 + d2
                else:
                    accuracy = 0.0
                    damage = int(attack_total * roll)
                    shield_damage, armor_damage, destroyed = _apply_damage(
                        game, target.ships, damage, shields
                    )
                if damage <= 0:
                    continue
                round_record.actions.append(
                    BattleActionRecord(
                        kind="fire",
                        token_id=token.tid,
                        target_id=target.tid,
                        weapon=battery.kind,
                        range=range_now,
                        accuracy=accuracy,
                        damage_shields=shield_damage,
                        damage_armor=armor_damage,
                        ships_destroyed=destroyed,
                    )
                )

        # Disengaging fleets escape at the end of the disengage round.
        if round_index + 1 >= rules.DISENGAGE_ROUNDS:
            for token in tokens:
                if (
                    not token.fled
                    and token.fleet.battle_plan.tactic == "disengage"
                    and token.alive(game)
                ):
                    token.fled = True
                    token.record.fled = True
                    round_record.actions.append(
                        BattleActionRecord(kind="flee", token_id=token.tid)
                    )

        record.rounds.append(round_record)

    # Close out the token records and remove destroyed ships/fleets.
    for token in tokens:
        token.record.count_end = len(token.alive(game))

    losses: Dict[int, int] = {}
    for fleet in cluster:
        losses.setdefault(fleet.owner_id, 0)
        destroyed = [s for s in fleet.ships if _ship_armor_remaining(game, s) <= 0]
        losses[fleet.owner_id] += len(destroyed)
        fleet.ships = [s for s in fleet.ships if _ship_armor_remaining(game, s) > 0]
        if not fleet.ships and fleet.id >= 0:
            game.remove_fleet(fleet.id)

    game.battles.append(record)

    owner_ids = sorted(losses)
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
    """Resolve battles wherever fleets of hostile owners share a location.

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
        # A battle needs an armed fleet with a hostile counterpart present
        # (two unarmed enemies passing each other is not a battle).
        if any(
            _side_attack(game, f.ships) > 0 and hostile(game, f.owner_id, g.owner_id)
            for f in cluster
            for g in cluster
        ):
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
    """Armed fleets bombard undefended planets of their enemies."""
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

        # Only fleets whose owner considers the planet's owner an enemy
        # open fire (bombardment is deliberate, unlike mutual combat).
        def bombards(fleet: Fleet) -> bool:
            owner = game.get_player(fleet.owner_id)
            return (
                fleet.owner_id != planet.owner_id
                and (owner is None or owner.relation_to(planet.owner_id) == "enemy")
            )

        hostile_attack = sum(
            _side_attack(game, f.ships) for f in orbiting if bombards(f)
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
