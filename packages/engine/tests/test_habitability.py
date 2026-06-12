"""Tests for habitability calculation."""

from stars.engine.habitability import habitability
from stars.models.galaxy import Planet
from stars.models.player import Race


def make_planet(gravity=50, temperature=50, radiation=50) -> Planet:
    return Planet(
        id=1, name="Test", x=0, y=0,
        gravity=gravity, temperature=temperature, radiation=radiation,
        ironium=50, boranium=50, germanium=50,
    )


def make_race(g=50, t=50, r=50) -> Race:
    return Race(name="Testers", ideal_gravity=g, ideal_temperature=t, ideal_radiation=r)


class TestHabitability:
    def test_perfect_world_is_100(self):
        assert habitability(make_race(), make_planet()) == 100

    def test_one_axis_at_tolerance_is_zero(self):
        # 50 away from ideal on one axis makes the planet uninhabitable
        planet = make_planet(gravity=100)
        assert habitability(make_race(), planet) == 0

    def test_beyond_tolerance_is_zero(self):
        planet = make_planet(gravity=0, temperature=100)
        assert habitability(make_race(g=75), planet) == 0

    def test_partial_habitability(self):
        # 25 away on one axis: comfort 0.5, others 1.0 -> (0.5)^(1/3) ~ 0.7937
        planet = make_planet(gravity=75)
        assert habitability(make_race(), planet) == 79

    def test_symmetric_around_ideal(self):
        race = make_race()
        below = habitability(race, make_planet(temperature=30))
        above = habitability(race, make_planet(temperature=70))
        assert below == above

    def test_all_axes_partial(self):
        # All 25 away: geometric mean of three 0.5s is 0.5
        planet = make_planet(gravity=25, temperature=75, radiation=25)
        assert habitability(make_race(), planet) == 50
