"""Race wizard: point budget, trait catalog, and race validation.

A race starts from the all-default template (which plays exactly like the
pre-wizard MVP race) and spends/earns points by deviating from it. A race
is buildable while its total spend stays within ``POINT_BUDGET``.

Like the shipyard catalogs, the pricing table below is this module's own
``rules.py`` — race-wizard balance numbers live HERE, cross-cutting
constants stay in ``engine/rules.py``.
"""

from __future__ import annotations

from typing import List, Tuple

from ..models.player import RESEARCH_FIELDS, Race
from .habitability import AXES

POINT_BUDGET = 100

# Implemented traits only: a trait becomes selectable when its behavior
# ships with its host feature (see CLAUDE.md roadmap). JOAT is the neutral
# default; SD = Space Demolition (double mine-laying rate + can detonate
# its own standard fields — see engine/minefields.py); PP = Packet Physics
# (faster mass drivers, starts with the energy to build one — see
# engine/packets.py); IFE = Improved Fuel
# Efficiency (15% less fuel, +1 propulsion); TT = Total Terraforming (extra
# terraform clicks per axis + 30% cheaper terraforming — engine/economy.py).
PRTS = ("JOAT", "SD", "PP")
LRTS = ("IFE", "TT")

PRT_COSTS = {"JOAT": 0, "SD": 25, "PP": 30}
PRT_STARTING_TECH = {"SD": {"construction": 2}, "PP": {"energy": 4}}
LRT_COSTS = {"IFE": 15, "TT": 20}
LRT_STARTING_TECH = {"IFE": {"propulsion": 1}}

IMMUNITY_COST = 45
NARROW_BAND_REFUND_PER_4_CLICKS = 1  # points back per 4 clicks of narrowing
MIN_BAND_WIDTH = 10

GROWTH_MIN, GROWTH_MAX = 0.05, 0.20
GROWTH_UP_COST = 15  # per +1% over 10%
GROWTH_DOWN_REFUND = 10  # per -1% under 10%

CPR_MIN, CPR_MAX, CPR_STEP = 700, 1500, 50
CPR_IMPROVE_COST = 8  # per step below 1000
CPR_WORSEN_REFUND = 5  # per step above 1000

CPF_MIN, CPF_MAX, CPF_STEP = 2000, 3000, 250
CPF_IMPROVE_COST = 12
CPF_WORSEN_REFUND = 8

FACTORY_OUTPUT_2_COST = 50

CPM_MIN, CPM_MAX, CPM_STEP = 800, 1200, 100
CPM_IMPROVE_COST = 10
CPM_WORSEN_REFUND = 7

MINE_OUTPUT_OPTIONS = {0.5: -15, 1.0: 0, 1.5: 25}

RESEARCH_MULT_OPTIONS = {0.5: 26, 0.75: 13, 1.0: 0, 1.25: -9, 1.5: -16}


def starting_tech(race: Race) -> dict:
    """Tech levels a race begins with, derived from its traits."""
    tech: dict = {}
    for field, level in PRT_STARTING_TECH.get(race.prt, {}).items():
        tech[field] = max(tech.get(field, 0), level)
    for lrt in sorted(race.lrts):
        for field, level in LRT_STARTING_TECH.get(lrt, {}).items():
            tech[field] = max(tech.get(field, 0), level)
    return tech


def race_cost(race: Race) -> int:
    """Points this race spends (negative deviations refund points)."""
    cost = 0

    # Habitability: immunity is expensive; narrowing the band earns points.
    for axis in AXES:
        if axis in race.immunities:
            cost += IMMUNITY_COST
            continue
        low, _ideal, high = race.hab_band(axis)
        width = high - low
        cost -= (100 - width) // 4 * NARROW_BAND_REFUND_PER_4_CLICKS

    # Growth rate, in whole percent steps from the 10% default.
    growth_pct = round(race.growth_rate * 100)
    if growth_pct > 10:
        cost += (growth_pct - 10) * GROWTH_UP_COST
    else:
        cost -= (10 - growth_pct) * GROWTH_DOWN_REFUND

    # Economy.
    cpr_steps = (1000 - race.colonists_per_resource) // CPR_STEP
    cost += cpr_steps * CPR_IMPROVE_COST if cpr_steps > 0 else cpr_steps * CPR_WORSEN_REFUND

    cpf_steps = (2500 - race.colonists_per_factory) // CPF_STEP
    cost += cpf_steps * CPF_IMPROVE_COST if cpf_steps > 0 else cpf_steps * CPF_WORSEN_REFUND

    if race.factory_output == 2:
        cost += FACTORY_OUTPUT_2_COST

    cpm_steps = (1000 - race.colonists_per_mine) // CPM_STEP
    cost += cpm_steps * CPM_IMPROVE_COST if cpm_steps > 0 else cpm_steps * CPM_WORSEN_REFUND

    cost += MINE_OUTPUT_OPTIONS.get(race.mine_output, 0)

    # Research multipliers.
    for field in RESEARCH_FIELDS:
        mult = race.research_cost_multipliers.get(field, 1.0)
        cost += RESEARCH_MULT_OPTIONS.get(mult, 0)

    # Traits.
    cost += PRT_COSTS.get(race.prt, 0)
    for lrt in race.lrts:
        cost += LRT_COSTS.get(lrt, 0)

    return cost


def validate_race(race: Race) -> Tuple[int, List[str]]:
    """(points_remaining, errors). A race is buildable when errors is empty."""
    errors: List[str] = []

    if not race.name or not race.name.strip():
        errors.append("Race name must not be empty")

    if race.prt not in PRTS:
        errors.append(f"Unknown or unimplemented primary trait: {race.prt}")
    for lrt in race.lrts:
        if lrt not in LRTS:
            errors.append(f"Unknown or unimplemented lesser trait: {lrt}")

    for axis in AXES:
        if axis in race.immunities:
            continue
        low, ideal, high = race.hab_band(axis)
        if not (0 <= low <= ideal <= high <= 100):
            errors.append(f"{axis} band must satisfy 0 <= low <= ideal <= high <= 100")
        elif high - low < MIN_BAND_WIDTH:
            errors.append(f"{axis} band must be at least {MIN_BAND_WIDTH} wide")
    for axis in race.immunities:
        if axis not in AXES:
            errors.append(f"Unknown immunity axis: {axis}")

    if not (GROWTH_MIN - 1e-9 <= race.growth_rate <= GROWTH_MAX + 1e-9):
        errors.append("Growth rate must be between 5% and 20%")

    def check_range(value: int, low: int, high: int, step: int, label: str) -> None:
        if not (low <= value <= high) or (value - low) % step != 0:
            errors.append(f"{label} must be {low}-{high} in steps of {step}")

    check_range(
        race.colonists_per_resource, CPR_MIN, CPR_MAX, CPR_STEP, "Colonists per resource"
    )
    check_range(
        race.colonists_per_factory, CPF_MIN, CPF_MAX, CPF_STEP, "Colonists per factory"
    )
    check_range(race.colonists_per_mine, CPM_MIN, CPM_MAX, CPM_STEP, "Colonists per mine")

    if race.factory_output not in (1, 2):
        errors.append("Factory output must be 1 or 2")
    if race.mine_output not in MINE_OUTPUT_OPTIONS:
        errors.append("Mine output must be 0.5, 1.0, or 1.5")

    for field, mult in race.research_cost_multipliers.items():
        if field not in RESEARCH_FIELDS:
            errors.append(f"Unknown research field: {field}")
        elif mult not in RESEARCH_MULT_OPTIONS:
            errors.append(f"Research multiplier for {field} must be one of "
                          f"{sorted(RESEARCH_MULT_OPTIONS)}")

    remaining = POINT_BUDGET - race_cost(race)
    if remaining < 0:
        errors.append(f"Race is over budget by {-remaining} points")
    return remaining, errors
