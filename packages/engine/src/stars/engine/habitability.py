"""Habitability calculation.

Each race has a per-axis habitability band (low, ideal, high). Inside the
band an axis contributes a comfort factor falling linearly from 1.0 at the
ideal to 0.0 at the band edge; the three factors combine as a geometric
mean. A planet outside any band is hostile: habitability goes NEGATIVE
(down to -45), and colonists on such worlds die faster the worse it is.
An axis the race is immune to is always perfectly comfortable.

The default race band (0, 50, 100) reproduces the original MVP formula
``1 - |value - 50| / 50`` exactly, so old saves behave unchanged.
"""

from __future__ import annotations

from ..models.galaxy import Planet
from ..models.player import Race
from . import rules

AXES = ("gravity", "temperature", "radiation")


def habitability(race: Race, planet: Planet) -> int:
    """Habitability of a planet for a race: -45..100."""
    factors = []
    hostility = 0.0
    for axis in AXES:
        if axis in race.immunities:
            factors.append(1.0)
            continue
        value = getattr(planet, axis)
        low, ideal, high = race.hab_band(axis)
        if low <= value <= high:
            side = (ideal - low) if value < ideal else (high - ideal)
            if side <= 0:
                comfort = 1.0 if value == ideal else 0.0
            else:
                comfort = max(0.0, 1.0 - abs(value - ideal) / side)
            factors.append(comfort)
        else:
            excess = (low - value) if value < low else (value - high)
            hostility += min(
                rules.MAX_HOSTILITY_PER_AXIS, excess * rules.HOSTILITY_PER_CLICK
            )
            factors.append(0.0)

    if hostility > 0:
        # An out-of-band world is hostile, never merely neutral: floor at -1.
        return -max(1, round(min(rules.MAX_TOTAL_HOSTILITY, hostility)))
    if any(f == 0.0 for f in factors):
        return 0
    geometric_mean = (factors[0] * factors[1] * factors[2]) ** (1.0 / 3.0)
    return round(100 * geometric_mean)
