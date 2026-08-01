"""Random events and the Mystery Trader (M8).

Two flavours of "the galaxy has its own agenda":

- **Random events** fire on a per-turn roll: a comet strikes a world
  (killing colonists but enriching its crust), or a mineral seam is
  discovered on an owned planet. They are rare enough to be news rather
  than noise.
- The **Mystery Trader** is a lone ship wandering between random points.
  A fleet that meets it carrying at least ``TRADER_PRICE`` kT of minerals
  hands them over and gets a tech level in the field it has neglected
  most — the classic "pay the stranger and hope" bargain.

Every roll comes from ``game.rng`` so replays stay identical.
"""

from __future__ import annotations

from typing import Optional

from ..models.events import GameEvent
from ..models.player import RESEARCH_FIELDS
from ..models.trader import MysteryTrader
from . import rules
from .game import GameState

MINERALS = ("ironium", "boranium", "germanium")


def _comet_strike(game: GameState) -> None:
    """A comet hits a random planet: people die, minerals enrich."""
    if not game.galaxy.planets:
        return
    planet = game.rng.choice(game.galaxy.planets)
    mineral = game.rng.choice(MINERALS)
    enrichment = game.rng.randint(*rules.COMET_ENRICHMENT_RANGE)
    setattr(
        planet,
        mineral,
        min(100, getattr(planet, mineral) + enrichment),
    )
    killed = 0
    if planet.owner_id is not None and planet.population > 0:
        killed = int(planet.population * rules.COMET_KILL_FRACTION)
        planet.population = max(0, planet.population - killed)

    text = (
        f"A comet struck {planet.name}: {mineral} concentration up "
        f"{enrichment}"
        + (f", {killed:,} colonists lost" if killed else "")
        + "."
    )
    for player in game.players:
        # Everyone hears about a comet; only the owner feels it.
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="comet",
                text=text,
                player_id=player.id,
                x=planet.x,
                y=planet.y,
            )
        )


def _mineral_discovery(game: GameState) -> None:
    """Surveyors find a seam on an inhabited world."""
    owned = [p for p in game.galaxy.planets if p.owner_id is not None]
    if not owned:
        return
    planet = game.rng.choice(owned)
    mineral = game.rng.choice(MINERALS)
    amount = game.rng.randint(*rules.DISCOVERY_AMOUNT_RANGE)
    setattr(
        planet,
        f"surface_{mineral}",
        getattr(planet, f"surface_{mineral}") + amount,
    )
    game.events.append(
        GameEvent(
            turn=game.turn,
            kind="mineral_discovery",
            text=(
                f"Surveyors on {planet.name} uncovered {amount} kT of "
                f"{mineral}."
            ),
            player_id=planet.owner_id,
            x=planet.x,
            y=planet.y,
        )
    )


def process_random_events(game: GameState) -> None:
    """Roll this turn's galactic events."""
    if game.rng.random() < rules.COMET_CHANCE:
        _comet_strike(game)
    if game.rng.random() < rules.DISCOVERY_CHANCE:
        _mineral_discovery(game)


# --- Mystery Trader ---


def _weakest_field(player) -> str:
    """The research field this player has neglected most."""
    return min(RESEARCH_FIELDS, key=lambda f: (player.tech_levels.get(f, 0), f))


def _spawn_trader(game: GameState) -> MysteryTrader:
    """Send a trader in from a random point toward another."""
    width, height = game.galaxy.width, game.galaxy.height
    trader = MysteryTrader(
        x=game.rng.uniform(0, width),
        y=game.rng.uniform(0, height),
        destination_x=game.rng.uniform(0, width),
        destination_y=game.rng.uniform(0, height),
    )
    game.trader = trader
    game.events.append(
        GameEvent(
            turn=game.turn,
            kind="mystery_trader",
            text=(
                "A Mystery Trader has been sighted. Meet it with minerals "
                "and it may share what it knows."
            ),
            player_id=None,
            x=trader.x,
            y=trader.y,
        )
    )
    return trader


def _trade_with(game: GameState, trader: MysteryTrader) -> bool:
    """Let the first fleet meeting the trader buy a tech level."""
    for fleet in list(game.fleets):
        if fleet.distance_to(trader.x, trader.y) > rules.TRADER_MEET_RADIUS:
            continue
        cargo = fleet.get_total_cargo()
        paid = cargo["ironium"] + cargo["boranium"] + cargo["germanium"]
        if paid < rules.TRADER_PRICE:
            continue

        # Take the goods: strip minerals from the fleet's holds.
        for ship in fleet.ships:
            ship.cargo_ironium = 0
            ship.cargo_boranium = 0
            ship.cargo_germanium = 0

        player = game.get_player(fleet.owner_id)
        if player is None:
            return False
        field = _weakest_field(player)
        player.tech_levels[field] = player.tech_levels.get(field, 0) + 1
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="mystery_trader",
                text=(
                    f"{fleet.name} traded {paid} kT to the Mystery Trader and "
                    f"came away with {field} tech {player.tech_levels[field]}."
                ),
                player_id=player.id,
                x=trader.x,
                y=trader.y,
            )
        )
        return True
    return False


def process_mystery_trader(game: GameState) -> None:
    """Move the trader along, resolve any meeting, and retire it at journey's
    end. When no trader is abroad, occasionally send a new one."""
    trader = game.trader
    if trader is None:
        if game.turn >= rules.TRADER_FIRST_TURN and (
            game.rng.random() < rules.TRADER_SPAWN_CHANCE
        ):
            _spawn_trader(game)
        return

    distance = trader.distance_to(trader.destination_x, trader.destination_y)
    reach = float(rules.TRADER_WARP * rules.TRADER_WARP)
    if distance <= reach:
        trader.x, trader.y = trader.destination_x, trader.destination_y
    else:
        ratio = reach / distance
        trader.x += (trader.destination_x - trader.x) * ratio
        trader.y += (trader.destination_y - trader.y) * ratio

    if _trade_with(game, trader):
        game.trader = None  # it got what it came for and moved on
        return

    if distance <= reach:
        game.trader = None  # reached the far edge and slipped away


def find_trader(game: GameState) -> Optional[MysteryTrader]:
    """The trader currently abroad, if any."""
    return game.trader
