"""Tests for planetary economy: resources, mining, population growth."""

from stars.engine import rules
from stars.engine.economy import planet_resources, process_mining, grow_population
from stars.models.galaxy import Planet
from stars.models.player import Race


def make_planet(**kwargs) -> Planet:
    defaults = dict(
        id=1, name="Test", x=0, y=0,
        gravity=50, temperature=50, radiation=50,
        ironium=50, boranium=50, germanium=50,
        owner_id=1,
    )
    defaults.update(kwargs)
    return Planet(**defaults)


def make_race(**kwargs) -> Race:
    return Race(name="Testers", **kwargs)


class TestResources:
    def test_population_only(self):
        planet = make_planet(population=10_000)
        assert planet_resources(planet) == 10

    def test_factories_add_output(self):
        planet = make_planet(population=10_000, factories=4)
        assert planet_resources(planet) == 14

    def test_factories_limited_by_population(self):
        # 10000 colonists can only operate 10000/2500 = 4 factories
        planet = make_planet(population=10_000, factories=100)
        assert planet_resources(planet) == 14


class TestMiningRates:
    def test_rates_match_extraction(self):
        from stars.engine.economy import mining_rates

        planet = make_planet(population=10_000, mines=10, ironium=50, boranium=80, germanium=20)
        rates = mining_rates(planet)
        assert rates == {"ironium": 5, "boranium": 8, "germanium": 2}
        process_mining(planet)
        assert planet.surface_ironium == 5
        assert planet.surface_boranium == 8
        assert planet.surface_germanium == 2

    def test_rates_zero_without_workers(self):
        from stars.engine.economy import mining_rates

        planet = make_planet(population=0, mines=10)
        assert mining_rates(planet) == {"ironium": 0, "boranium": 0, "germanium": 0}


class TestMining:
    def test_basic_extraction(self):
        planet = make_planet(population=10_000, mines=10, ironium=50)
        process_mining(planet)
        assert planet.surface_ironium == 5  # 10 mines * 50/100

    def test_mines_limited_by_population(self):
        # 2000 colonists operate only 2 mines
        planet = make_planet(population=2_000, mines=10, ironium=100)
        process_mining(planet)
        assert planet.surface_ironium == 2

    def test_no_population_no_mining(self):
        planet = make_planet(population=0, mines=10)
        process_mining(planet)
        assert planet.surface_ironium == 0

    def test_depletion(self):
        planet = make_planet(population=200_000, mines=200, ironium=100)
        process_mining(planet)  # mines 200 kT -> concentration drops by 2
        assert planet.surface_ironium == 200
        assert planet.ironium == 98

    def test_depletion_accumulates_across_turns(self):
        planet = make_planet(population=100_000, mines=60, ironium=100)
        process_mining(planet)  # 60 kT, counter 60
        assert planet.ironium == 100
        process_mining(planet)  # +60 kT, counter 120 -> -1, counter 20
        assert planet.ironium == 99

    def test_concentration_floor(self):
        planet = make_planet(population=1_000_000, mines=1000, ironium=2)
        for _ in range(50):
            process_mining(planet)
        assert planet.ironium >= rules.MIN_MINERAL_CONCENTRATION


class TestGrowth:
    def test_growth_on_perfect_world(self):
        planet = make_planet(population=100_000)
        grow_population(planet, make_race(), turn=1)
        # hab 100, below 25% of 1M cap: full 10% growth
        assert planet.population == 110_000

    def test_growth_scaled_by_habitability(self):
        # gravity 75 -> hab 79
        planet = make_planet(population=100_000, gravity=75)
        grow_population(planet, make_race(), turn=1)
        assert planet.population == 100_000 + int(100_000 * 0.10 * 0.79)

    def test_crowding_slows_growth(self):
        # at 50% of cap: factor ((1-0.5)^2)*16/9 = 4/9
        planet = make_planet(population=500_000)
        grow_population(planet, make_race(), turn=1)
        expected = 500_000 + int(500_000 * 0.10 * (0.25 * 16 / 9))
        assert planet.population == expected

    def test_no_growth_at_cap(self):
        planet = make_planet(population=1_000_000)
        grow_population(planet, make_race(), turn=1)
        assert planet.population == 1_000_000

    def test_population_dies_on_hostile_world(self):
        planet = make_planet(population=10_000, gravity=0)
        race = make_race(ideal_gravity=100)
        grow_population(planet, race, turn=1)
        assert planet.population == 9_500

    def test_colony_death_reverts_ownership(self):
        planet = make_planet(population=10, gravity=0)
        race = make_race(ideal_gravity=100)
        event = None
        for turn in range(1, 50):
            event = grow_population(planet, race, turn=turn)
            if event:
                break
        assert planet.population == 0
        assert planet.owner_id is None
        assert event is not None
        assert event.kind == "population_died"
        assert event.player_id == 1
