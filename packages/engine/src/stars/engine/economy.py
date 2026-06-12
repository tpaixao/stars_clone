"""Planetary economy: resources, mining, population growth."""

from __future__ import annotations

from typing import Optional

from ..models.events import GameEvent
from ..models.galaxy import Planet
from ..models.player import Race
from . import rules
from .habitability import habitability


def planet_resources(planet: Planet) -> int:
    """Resource output of a planet per turn.

    Population works (1 resource per 1000 colonists) and operates factories
    (each factory yields 1 resource, limited by available workers).
    """
    pop_resources = planet.population // rules.COLONISTS_PER_RESOURCE
    operable_factories = min(
        planet.factories, planet.population // rules.COLONISTS_PER_FACTORY
    )
    return pop_resources + operable_factories


def process_mining(planet: Planet) -> None:
    """Extract minerals to the planet's surface stockpile and deplete deposits.

    Each operable mine extracts concentration/100 kT of each mineral per turn.
    Every MINERAL_DEPLETION_STEP kT cumulatively mined reduces that mineral's
    concentration by 1, floored at MIN_MINERAL_CONCENTRATION.
    """
    operable_mines = min(planet.mines, planet.population // rules.COLONISTS_PER_MINE)
    if operable_mines <= 0:
        return

    for mineral in ("ironium", "boranium", "germanium"):
        concentration = getattr(planet, mineral)
        mined = int(operable_mines * concentration / 100)
        if mined <= 0:
            continue
        setattr(planet, f"surface_{mineral}", getattr(planet, f"surface_{mineral}") + mined)

        counter_attr = f"mined_{mineral}_total"
        counter = getattr(planet, counter_attr) + mined
        while counter >= rules.MINERAL_DEPLETION_STEP:
            counter -= rules.MINERAL_DEPLETION_STEP
            concentration = max(rules.MIN_MINERAL_CONCENTRATION, concentration - 1)
        setattr(planet, mineral, concentration)
        setattr(planet, counter_attr, counter)


def grow_population(planet: Planet, race: Race, turn: int) -> Optional[GameEvent]:
    """Apply one turn of population growth or death to an owned planet.

    On uninhabitable (hab 0) worlds population shrinks each turn. A colony
    that reaches zero population reverts the planet to unowned; that case
    returns an event for the former owner.
    """
    hab = habitability(race, planet)

    if hab <= 0:
        deaths = max(1, int(planet.population * rules.HOSTILE_WORLD_DEATH_RATE))
        planet.population = max(0, planet.population - deaths)
    else:
        cap = int(rules.MAX_PLANET_POPULATION * hab / 100)
        if planet.population >= cap:
            planet.population = cap
        else:
            growth = planet.population * race.growth_rate * hab / 100
            crowding = planet.population / cap
            if crowding > rules.CROWDING_THRESHOLD:
                growth *= ((1 - crowding) ** 2) * 16 / 9
            planet.population = min(cap, planet.population + int(growth))

    if planet.population <= 0:
        event = GameEvent(
            turn=turn,
            kind="population_died",
            text=f"The colony on {planet.name} has died out.",
            player_id=planet.owner_id,
            x=planet.x,
            y=planet.y,
        )
        planet.owner_id = None
        return event
    return None
