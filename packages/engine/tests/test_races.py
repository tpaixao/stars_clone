"""Race model: habitability bands, wizard budget, economy/research hooks."""

from stars.engine import racewizard
from stars.engine.economy import grow_population, mining_rates, planet_resources
from stars.engine.game import create_new_game
from stars.engine.habitability import habitability
from stars.engine.research import cost_for_level
from stars.io.serializer import Serializer
from stars.models.galaxy import Planet
from stars.models.player import Race


def planet(gravity=50, temperature=50, radiation=50, **kw):
    kw.setdefault("ironium", 50)
    kw.setdefault("boranium", 50)
    kw.setdefault("germanium", 50)
    return Planet(
        id=1, name="P", x=0, y=0,
        gravity=gravity, temperature=temperature, radiation=radiation, **kw
    )


class TestHabitabilityBands:
    def test_default_race_matches_legacy_formula(self):
        race = Race(name="Default")
        # 1 - |v-50|/50 per axis, geometric mean * 100
        assert habitability(race, planet()) == 100
        assert habitability(race, planet(gravity=75)) == round(100 * 0.5 ** (1 / 3))
        assert habitability(race, planet(gravity=100)) == 0

    def test_narrow_band_shrinks_habitable_range(self):
        race = Race(name="Picky", gravity_low=40, gravity_high=60)
        assert habitability(race, planet(gravity=50)) == 100
        assert habitability(race, planet(gravity=55)) == round(100 * 0.5 ** (1 / 3))
        assert habitability(race, planet(gravity=61)) < 0  # outside the band

    def test_negative_hab_scales_and_caps(self):
        race = Race(
            name="Picky",
            gravity_low=40, gravity_high=60,
            temperature_low=40, temperature_high=60,
            radiation_low=40, radiation_high=60,
        )
        just_out = habitability(race, planet(gravity=64))  # 4 clicks out
        far_out = habitability(race, planet(gravity=100))  # 40 clicks out
        assert just_out == -2  # 4 * 0.5
        assert far_out == -15  # per-axis cap
        hell = habitability(race, planet(gravity=100, temperature=0, radiation=100))
        assert hell == -45  # total cap

    def test_immunity_ignores_the_axis(self):
        race = Race(name="Immune", immunities={"gravity"})
        assert habitability(race, planet(gravity=0)) == 100
        assert habitability(race, planet(gravity=0, temperature=75)) == round(
            100 * 0.5 ** (1 / 3)
        )

    def test_negative_hab_kills_faster_than_zero_hab(self):
        race = Race(
            name="Picky",
            gravity_low=40, gravity_high=60,
        )
        zero_world = planet(gravity=60, owner_id=1, population=100_000)
        hostile_world = planet(gravity=100, owner_id=1, population=100_000)
        grow_population(zero_world, Race(name="D", gravity_low=40, gravity_high=60), 1)
        grow_population(hostile_world, race, 1)
        # gravity=60 is the band edge -> hab 0 -> base death rate only;
        # gravity=100 is -15 hab -> base + 15*0.001 extra
        assert hostile_world.population < zero_world.population


class TestRaceWizard:
    def test_default_race_spends_nothing(self):
        remaining, errors = racewizard.validate_race(Race(name="Plain"))
        assert errors == []
        assert remaining == racewizard.POINT_BUDGET

    def test_growth_and_ife_cost_points(self):
        race = Race(name="Fast", growth_rate=0.15, lrts={"IFE"})
        remaining, errors = racewizard.validate_race(race)
        assert errors == []
        assert remaining == racewizard.POINT_BUDGET - 5 * 15 - 15

    def test_narrow_bands_refund_points(self):
        race = Race(name="Picky", gravity_low=40, gravity_high=60)
        # Band narrowed from width 100 to 20: (100-20)//4 = 20 points back.
        assert racewizard.race_cost(race) == -20

    def test_over_budget_is_an_error(self):
        race = Race(
            name="Greedy",
            growth_rate=0.20,
            factory_output=2,
            immunities={"gravity", "temperature", "radiation"},
        )
        remaining, errors = racewizard.validate_race(race)
        assert remaining < 0
        assert any("over budget" in e for e in errors)

    def test_invalid_band_and_trait_rejected(self):
        race = Race(name="Broken", gravity_low=60, gravity_high=40, lrts={"XYZ"})
        _, errors = racewizard.validate_race(race)
        assert any("gravity band" in e for e in errors)
        assert any("lesser trait" in e for e in errors)

    def test_ife_grants_starting_propulsion(self):
        game = create_new_game(
            ["Alice", "Bob"],
            galaxy_size="small",
            seed=3,
            races=[Race(name="Scoopers", lrts={"IFE"}), None],
        )
        assert game.players[0].tech_levels["propulsion"] == 1
        assert game.players[1].tech_levels["propulsion"] == 0

    def test_custom_race_shapes_homeworld(self):
        race = Race(name="Hot", ideal_temperature=90, temperature_low=60,
                    temperature_high=100)
        game = create_new_game(
            ["Alice", "Bob"], galaxy_size="small", seed=3, races=[race, None]
        )
        home = game.galaxy.get_planet(game.players[0].home_world_id)
        assert home.temperature == 90
        assert habitability(race, home) == 100


class TestRaceEconomyHooks:
    def test_factory_output_two_doubles_factory_yield(self):
        p = planet(owner_id=1, population=100_000, factories=20)
        base = planet_resources(p, Race(name="D"))
        boosted = planet_resources(p, Race(name="F", factory_output=2))
        assert base == 100 + 20
        assert boosted == 100 + 40

    def test_colonists_per_resource(self):
        p = planet(owner_id=1, population=100_000)
        rich = planet_resources(p, Race(name="R", colonists_per_resource=700))
        poor = planet_resources(p, Race(name="P", colonists_per_resource=1500))
        assert rich == 100_000 // 700
        assert poor == 100_000 // 1500

    def test_mine_output_multiplier(self):
        p = planet(owner_id=1, population=100_000, mines=10, ironium=80,
                   boranium=80, germanium=80)
        base = mining_rates(p, Race(name="D"))
        boosted = mining_rates(p, Race(name="M", mine_output=1.5))
        assert boosted["ironium"] == int(base["ironium"] * 1.5)

    def test_research_multiplier_changes_cost(self):
        assert cost_for_level(0) == 50
        assert cost_for_level(0, 0.5) == 25
        assert cost_for_level(0, 1.5) == 75


class TestRaceSerialization:
    def test_full_race_roundtrips(self):
        race = Race(
            name="Fancy",
            gravity_low=30, ideal_gravity=45, gravity_high=70,
            immunities={"radiation"},
            growth_rate=0.15,
            colonists_per_resource=800,
            factory_output=2,
            mine_output=1.5,
            research_cost_multipliers={"weapons": 0.5, "energy": 1.5},
            lrts={"IFE"},
        )
        ser = Serializer()
        restored = ser.dict_to_race(ser.race_to_dict(race))
        assert restored == race

    def test_pre_wizard_race_dict_gets_defaults(self):
        ser = Serializer()
        restored = ser.dict_to_race(
            {"name": "Old", "ideal_gravity": 60, "growth_rate": 0.12}
        )
        assert restored.gravity_low == 0
        assert restored.gravity_high == 100
        assert restored.prt == "JOAT"
        assert restored.lrts == set()
        assert restored.colonists_per_resource == 1000
