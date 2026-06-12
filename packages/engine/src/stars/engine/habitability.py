"""Habitability calculation."""

from __future__ import annotations

from ..models.galaxy import Planet
from ..models.player import Race
from . import rules


def habitability(race: Race, planet: Planet) -> int:
    """Habitability of a planet for a race, 0-100.

    Each environment axis contributes a comfort factor that falls linearly
    from 1.0 at the race's ideal value to 0.0 at HAB_TOLERANCE away. If any
    axis is intolerable the planet is uninhabitable. Otherwise the factors
    combine as a geometric mean.
    """
    factors = []
    for value, ideal in (
        (planet.gravity, race.ideal_gravity),
        (planet.temperature, race.ideal_temperature),
        (planet.radiation, race.ideal_radiation),
    ):
        comfort = max(0.0, 1.0 - abs(value - ideal) / rules.HAB_TOLERANCE)
        if comfort == 0.0:
            return 0
        factors.append(comfort)

    geometric_mean = (factors[0] * factors[1] * factors[2]) ** (1.0 / 3.0)
    return round(100 * geometric_mean)
