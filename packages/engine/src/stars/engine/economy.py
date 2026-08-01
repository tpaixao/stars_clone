"""Planetary economy: resources, mining, production, population growth."""

from __future__ import annotations

from typing import Dict, Optional, Tuple, TYPE_CHECKING

from ..models.events import GameEvent
from ..models.fleet import Fleet, Ship
from ..models.galaxy import Planet
from ..models.player import Player, Race
from ..models.production import TERRAFORM_ITEM_AXES
from . import rules
from .habitability import habitability

if TYPE_CHECKING:
    from .game import GameState


def planet_resources(planet: Planet, race: Optional[Race] = None) -> int:
    """Resource output of a planet per turn.

    Population works (1 resource per ``colonists_per_resource``) and
    operates factories (each yields ``factory_output``, limited by
    available workers). Without a race the pre-wizard defaults apply.
    """
    cpr = race.colonists_per_resource if race else rules.COLONISTS_PER_RESOURCE
    cpf = race.colonists_per_factory if race else rules.COLONISTS_PER_FACTORY
    output = race.factory_output if race else 1
    pop_resources = planet.population // cpr
    operable_factories = min(planet.factories, planet.population // cpf)
    return pop_resources + operable_factories * output


def mining_rates(planet: Planet, race: Optional[Race] = None) -> Dict[str, int]:
    """kT of each mineral the planet will extract this turn.

    Each operable mine extracts ``concentration/100 * mine_output`` kT.
    """
    cpm = race.colonists_per_mine if race else rules.COLONISTS_PER_MINE
    mine_output = race.mine_output if race else 1.0
    operable_mines = min(planet.mines, planet.population // cpm)
    return {
        mineral: max(
            0, int(operable_mines * getattr(planet, mineral) / 100 * mine_output)
        )
        for mineral in ("ironium", "boranium", "germanium")
    }


def process_mining(planet: Planet, race: Optional[Race] = None) -> None:
    """Extract minerals to the planet's surface stockpile and deplete deposits.

    Every MINERAL_DEPLETION_STEP kT cumulatively mined reduces that mineral's
    concentration by 1, floored at MIN_MINERAL_CONCENTRATION.
    """
    for mineral, mined in mining_rates(planet, race).items():
        concentration = getattr(planet, mineral)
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
        # Any hab <= 0 world kills the base rate; negative hab kills faster.
        rate = rules.HOSTILE_WORLD_DEATH_RATE + (
            -hab * rules.HOSTILE_DEATH_PER_NEG_HAB
        )
        deaths = max(1, int(planet.population * rate))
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


def terraform_limit(player: Player, axis: str) -> int:
    """Max clicks this player may move an axis away from its original value.

    Gated on biotechnology paired with the axis's field (gravity<->propulsion,
    temperature<->energy, radiation<->weapons); the Total Terraforming LRT
    adds a flat bonus (usable even at tech 0).
    """
    paired = rules.TERRAFORM_PAIRED_FIELD[axis]
    base = min(
        player.tech_levels.get("biotechnology", 0),
        player.tech_levels.get(paired, 0),
    )
    clicks = base * rules.TERRAFORM_CLICKS_PER_TECH
    if "TT" in player.race.lrts:
        clicks += rules.TERRAFORM_TT_BONUS
    return clicks


def terraform_blocker(
    game: "GameState", planet: Planet, axis: str
) -> Optional[str]:
    """Why one more terraform click on this axis cannot run, or None."""
    owner = game.get_player(planet.owner_id) if planet.owner_id else None
    if owner is None:
        return "planet is unowned"
    race = owner.race
    if axis in race.immunities:
        return f"your race is immune to {axis}"
    value = getattr(planet, axis)
    ideal = getattr(race, f"ideal_{axis}")
    if value == ideal:
        return f"{axis} is already ideal"
    step = 1 if ideal > value else -1
    if abs(value + step - planet.original_env(axis)) > terraform_limit(owner, axis):
        return f"the {axis} terraform limit is reached (research further)"
    return None


def item_unit_cost(
    game: "GameState",
    item_type: str,
    design_id: Optional[int],
    planet: Optional[Planet] = None,
) -> Tuple[int, int, int, int]:
    """Cost of one unit as (resources, ironium, boranium, germanium).

    A starbase replacing an existing one is an UPGRADE: each cost component
    is the delta over the current starbase's design, with resources floored
    at STARBASE_UPGRADE_MIN_FRACTION of the new design's cost.
    """
    if item_type == "mine":
        return rules.MINE_COST
    if item_type == "factory":
        return rules.FACTORY_COST
    if item_type == "defense":
        return rules.DEFENSE_COST
    if item_type == "stargate":
        return rules.STARGATE_COST
    if item_type == "mass_driver":
        return rules.MASS_DRIVER_COST
    if item_type in TERRAFORM_ITEM_AXES:
        res, ir, bo, ge = rules.TERRAFORM_COST
        owner = game.get_player(planet.owner_id) if planet and planet.owner_id else None
        if owner is not None and "TT" in owner.race.lrts:
            res = max(1, int(res * rules.TERRAFORM_TT_COST_FACTOR))
        return (res, ir, bo, ge)
    if item_type == "ship":
        design = game.ship_designs[design_id]
        return (
            design.cost_resources,
            design.cost_ironium,
            design.cost_boranium,
            design.cost_germanium,
        )
    if item_type == "starbase":
        design = game.ship_designs[design_id]
        new = (
            design.cost_resources,
            design.cost_ironium,
            design.cost_boranium,
            design.cost_germanium,
        )
        old_design = None
        if planet is not None and planet.starbase is not None:
            old_design = game.ship_designs.get(planet.starbase.design_id)
        if old_design is None:
            return new
        old = (
            old_design.cost_resources,
            old_design.cost_ironium,
            old_design.cost_boranium,
            old_design.cost_germanium,
        )
        delta = tuple(max(n - o, 0) for n, o in zip(new, old))
        floor = max(1, int(new[0] * rules.STARBASE_UPGRADE_MIN_FRACTION))
        return (max(delta[0], floor), delta[1], delta[2], delta[3])
    raise ValueError(f"Unknown production item type: {item_type}")


def process_production(game: "GameState", planet: Planet, available: int) -> None:
    """Spend a planet's resource output down its production queue.

    A unit "starts" only once its full mineral cost is on the surface
    (minerals deducted up front). Resources then accumulate as progress until
    the unit completes. An unaffordable mineral cost stalls the whole queue.
    Leftover resources at the end of the queue are discarded.
    """
    while available > 0 and planet.production_queue:
        item = planet.production_queue[0]
        res_cost, ir_cost, bo_cost, ge_cost = item_unit_cost(
            game, item.item_type, item.design_id, planet
        )

        if item.item_type == "ship" and not item.minerals_paid:
            # Ships need an orbital dock big enough for the hull.
            design = game.ship_designs.get(item.design_id)
            if design is not None and not dock_allows(game, planet, design):
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="production_stalled",
                        text=(
                            f"Production on {planet.name} is stalled: no "
                            f"starbase dock able to build {design.name}."
                        ),
                        player_id=planet.owner_id,
                        x=planet.x,
                        y=planet.y,
                    )
                )
                return

        # Items that can never complete are skipped (not stalled on): a
        # terraform click past the ideal/limit, or defenses at the cap.
        if not item.minerals_paid:
            skip_reason = None
            if item.item_type in TERRAFORM_ITEM_AXES:
                skip_reason = terraform_blocker(
                    game, planet, TERRAFORM_ITEM_AXES[item.item_type]
                )
            elif (
                item.item_type == "defense"
                and planet.defenses >= rules.MAX_DEFENSES
            ):
                skip_reason = (
                    f"the maximum of {rules.MAX_DEFENSES} defenses is built"
                )
            if skip_reason:
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="production_skipped",
                        text=(
                            f"{planet.name} skipped {item.item_type}: "
                            f"{skip_reason}."
                        ),
                        player_id=planet.owner_id,
                        x=planet.x,
                        y=planet.y,
                    )
                )
                planet.production_queue.pop(0)
                continue

        if not item.minerals_paid:
            if (
                planet.surface_ironium < ir_cost
                or planet.surface_boranium < bo_cost
                or planet.surface_germanium < ge_cost
            ):
                game.events.append(
                    GameEvent(
                        turn=game.turn,
                        kind="production_stalled",
                        text=(
                            f"Production on {planet.name} is stalled: "
                            f"not enough surface minerals for {item.item_type}."
                        ),
                        player_id=planet.owner_id,
                        x=planet.x,
                        y=planet.y,
                    )
                )
                return
            planet.surface_ironium -= ir_cost
            planet.surface_boranium -= bo_cost
            planet.surface_germanium -= ge_cost
            item.minerals_paid = True

        invest = min(available, res_cost - item.progress)
        item.progress += invest
        available -= invest

        if item.progress >= res_cost:
            _complete_unit(game, planet, item.item_type, item.design_id)
            item.progress = 0
            item.minerals_paid = False
            item.quantity -= 1
            if item.quantity <= 0:
                planet.production_queue.pop(0)


def dock_allows(game: "GameState", planet: Planet, design) -> bool:
    """Whether the planet's starbase can build ships of this design."""
    from . import shipyard

    if planet.starbase is None:
        return False
    base_design = game.ship_designs.get(planet.starbase.design_id)
    if base_design is None:
        return False
    capacity = shipyard.dock_capacity_of(base_design)
    if capacity == 0:
        return False
    if capacity < 0:
        return True
    return design.mass <= capacity


def _complete_unit(
    game: "GameState", planet: Planet, item_type: str, design_id: Optional[int]
) -> None:
    """Apply the effect of one completed production unit."""
    if item_type == "starbase":
        design = game.ship_designs[design_id]
        planet.starbase = Ship(id=game.allocate_ship_id(), design_id=design.id)
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="starbase_built",
                text=f"{planet.name} has built the {design.name} starbase.",
                player_id=planet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return
    if item_type == "mine":
        planet.mines += 1
        return
    if item_type == "factory":
        planet.factories += 1
        return
    if item_type == "defense":
        planet.defenses += 1
        return
    if item_type in TERRAFORM_ITEM_AXES:
        axis = TERRAFORM_ITEM_AXES[item_type]
        owner = game.get_player(planet.owner_id)
        # Snapshot the pre-terraforming value the first time an axis moves
        # (the anchor for the tech-based terraform limit).
        if getattr(planet, f"original_{axis}") is None:
            setattr(planet, f"original_{axis}", getattr(planet, axis))
        value = getattr(planet, axis)
        ideal = getattr(owner.race, f"ideal_{axis}")
        setattr(planet, axis, value + (1 if ideal > value else -1))
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="terraformed",
                text=(
                    f"{planet.name} {axis} terraformed to "
                    f"{getattr(planet, axis)}."
                ),
                player_id=planet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return
    if item_type == "stargate":
        planet.has_stargate = True
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="stargate_built",
                text=f"{planet.name} has built a stargate.",
                player_id=planet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return
    if item_type == "mass_driver":
        planet.has_mass_driver = True
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="mass_driver_built",
                text=f"{planet.name} has built a mass driver.",
                player_id=planet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return

    # Ship: spawn as a new single-ship fleet in orbit
    design = game.ship_designs[design_id]
    ship = Ship(
        id=game.allocate_ship_id(),
        design_id=design.id,
        fuel=design.fuel_capacity,
    )
    fleet = Fleet(
        id=game.allocate_fleet_id(),
        name=f"{design.name} #{game.next_fleet_id - 1}",
        owner_id=planet.owner_id,
        x=planet.x,
        y=planet.y,
        ships=[ship],
    )
    game.add_fleet(fleet)
    player = game.get_player(planet.owner_id)
    if player:
        player.known_fleets.add(fleet.id)
    game.events.append(
        GameEvent(
            turn=game.turn,
            kind="ship_built",
            text=f"{planet.name} has built a new {design.name}.",
            player_id=planet.owner_id,
            x=planet.x,
            y=planet.y,
        )
    )
