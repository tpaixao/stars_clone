"""Remote mining and ship scrapping (M7 logistics).

**Remote mining**: a fleet carrying mining robots, parked over an
*uninhabited* planet with ``remote_mining`` on, digs ore onto that planet's
surface every turn — where a freighter can pick it up. Robots dig each
mineral in proportion to its concentration, exactly like colonist mining
(``economy.process_mining``), and deplete the deposits the same way. They
refuse to work an inhabited world: that is the owner's ore.

**Scrapping**: a fleet in orbit of an owned planet can be broken up for a
fraction of its designs' mineral cost, more when a starbase is there to do
the work properly.
"""

from __future__ import annotations

from typing import Dict

from ..models.events import GameEvent
from ..models.fleet import Fleet
from ..models.galaxy import Planet
from . import rules
from .game import GameState

MINERALS = ("ironium", "boranium", "germanium")


def mine_yield(planet: Planet, rate: int) -> Dict[str, int]:
    """kT of each mineral ``rate`` robot-units dig from a planet per turn."""
    return {
        mineral: max(0, int(rate * getattr(planet, mineral) / 100))
        for mineral in MINERALS
    }


def process_remote_mining(game: GameState) -> None:
    """Run one turn of remote mining for every parked, active miner fleet."""
    for fleet in game.fleets:
        if not fleet.remote_mining or fleet.is_moving():
            continue
        rate = fleet.get_mining_rate(game.ship_designs)
        if rate <= 0:
            continue
        planet = next(
            (
                p
                for p in game.galaxy.planets
                if p.owner_id is None and fleet.distance_to(p.x, p.y) <= 0.1
            ),
            None,
        )
        if planet is None:
            # Parked somewhere with nothing to dig: say so, or the fleet
            # sits idle for turns with no explanation.
            game.events.append(
                GameEvent(
                    turn=game.turn,
                    kind="mining_idle",
                    text=(
                        f"{fleet.name} has nothing to mine here — robots need "
                        f"an uninhabited planet."
                    ),
                    player_id=fleet.owner_id,
                    x=fleet.x,
                    y=fleet.y,
                )
            )
            continue

        mined = mine_yield(planet, rate)
        total = sum(mined.values())
        if total <= 0:
            continue
        for mineral, amount in mined.items():
            if amount <= 0:
                continue
            setattr(
                planet,
                f"surface_{mineral}",
                getattr(planet, f"surface_{mineral}") + amount,
            )
            # Deplete the deposit exactly as colonist mining does.
            counter_attr = f"mined_{mineral}_total"
            counter = getattr(planet, counter_attr) + amount
            concentration = getattr(planet, mineral)
            while counter >= rules.MINERAL_DEPLETION_STEP:
                counter -= rules.MINERAL_DEPLETION_STEP
                concentration = max(
                    rules.REMOTE_MINE_MIN_CONCENTRATION, concentration - 1
                )
            setattr(planet, mineral, concentration)
            setattr(planet, counter_attr, counter)

        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="remote_mining",
                text=(
                    f"{fleet.name} mined {total} kT of minerals on "
                    f"{planet.name}."
                ),
                player_id=fleet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )


def scrap_fleet(game: GameState, fleet: Fleet, planet: Planet) -> str:
    """Break up a fleet at a planet, crediting recovered minerals.

    Cargo aboard is landed intact; the hulls themselves give back
    ``rules.SCRAP_RECOVERY`` of their mineral cost (or the higher starbase
    rate when a dock is there to dismantle them properly).
    """
    recovery = (
        rules.SCRAP_RECOVERY_STARBASE
        if planet.starbase is not None
        else rules.SCRAP_RECOVERY
    )
    recovered = {mineral: 0 for mineral in MINERALS}
    for ship in fleet.ships:
        design = game.ship_designs.get(ship.design_id)
        if design is not None:
            recovered["ironium"] += int(design.cost_ironium * recovery)
            recovered["boranium"] += int(design.cost_boranium * recovery)
            recovered["germanium"] += int(design.cost_germanium * recovery)
        # Whatever the ship was carrying simply lands.
        recovered["ironium"] += ship.cargo_ironium
        recovered["boranium"] += ship.cargo_boranium
        recovered["germanium"] += ship.cargo_germanium
        planet.population += ship.cargo_colonists

    for mineral, amount in recovered.items():
        setattr(
            planet,
            f"surface_{mineral}",
            getattr(planet, f"surface_{mineral}") + amount,
        )

    ships = len(fleet.ships)
    game.remove_fleet(fleet.id)
    text = (
        f"{fleet.name} ({ships} ship(s)) was scrapped at {planet.name}, "
        f"recovering {recovered['ironium']} kT ironium, "
        f"{recovered['boranium']} kT boranium and "
        f"{recovered['germanium']} kT germanium."
    )
    game.events.append(
        GameEvent(
            turn=game.turn,
            kind="scrapped",
            text=text,
            player_id=fleet.owner_id,
            x=planet.x,
            y=planet.y,
        )
    )
    return f"Scrapped {fleet.name} at {planet.name}"
