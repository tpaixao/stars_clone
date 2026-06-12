"""Galaxy generation."""

from __future__ import annotations

import random
from typing import Optional, List

from ..models.galaxy import Galaxy, Planet
from ..models.fleet import Fleet, Ship, ShipDesign
from ..models.player import Player, Race
from . import rules


# Default ship design for starting scout
DEFAULT_SCOUT_DESIGN = ShipDesign(
    id=1,
    name="Long Range Scout",
    fuel_capacity=100,
    scanner_range=60.0,
    warp_efficiency=1.0,
)

# Planet name components
NAME_PREFIXES = [
    "Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta",
    "Iota", "Kappa", "Lambda", "Mu", "Nu", "Xi", "Omicron", "Pi", "Rho",
    "Sigma", "Tau", "Upsilon", "Phi", "Chi", "Psi", "Omega"
]
NAME_SUFFIXES = [
    "Prime", "Major", "Minor", "I", "II", "III", "IV", "V", "VI", "VII",
    "Centauri", "Eridani", "Cygni", "Draconis", "Hydrae", "Leonis"
]


class GalaxyGenerator:
    """Generates new galaxies and game setups."""

    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random(seed)

    def generate_planet_name(self, index: int) -> str:
        """Generate a unique planet name."""
        prefix = NAME_PREFIXES[index % len(NAME_PREFIXES)]
        suffix = NAME_SUFFIXES[(index // len(NAME_PREFIXES)) % len(NAME_SUFFIXES)]
        return f"{prefix} {suffix}"

    def generate_planet(self, planet_id: int, width: float, height: float) -> Planet:
        """Generate a random planet."""
        return Planet(
            id=planet_id,
            name=self.generate_planet_name(planet_id),
            x=self.rng.uniform(10, width - 10),
            y=self.rng.uniform(10, height - 10),
            gravity=self.rng.randint(0, 100),
            temperature=self.rng.randint(0, 100),
            radiation=self.rng.randint(0, 100),
            ironium=self.rng.randint(10, 100),
            boranium=self.rng.randint(10, 100),
            germanium=self.rng.randint(10, 100),
        )

    def generate_galaxy(
        self,
        width: float = 200.0,
        height: float = 200.0,
        num_planets: int = 50,
        min_distance: float = 10.0,
    ) -> Galaxy:
        """Generate a new galaxy with randomly placed planets.

        Args:
            width: Galaxy width in light-years
            height: Galaxy height in light-years
            num_planets: Target number of planets
            min_distance: Minimum distance between planets
        """
        planets: List[Planet] = []
        max_attempts = num_planets * 10

        for attempt in range(max_attempts):
            if len(planets) >= num_planets:
                break

            planet = self.generate_planet(len(planets), width, height)

            # Check minimum distance from existing planets
            too_close = False
            for existing in planets:
                if planet.distance_to_planet(existing) < min_distance:
                    too_close = True
                    break

            if not too_close:
                planets.append(planet)

        return Galaxy(width=width, height=height, planets=planets)

    def generate_homeworld(
        self, planet: Planet, player: Player, population: Optional[int] = None
    ) -> None:
        """Set up a planet as a player's homeworld."""
        planet.owner_id = player.id
        planet.population = (
            population if population is not None else rules.HOMEWORLD_POPULATION
        )
        # Set environment to player's ideal
        planet.gravity = player.race.ideal_gravity
        planet.temperature = player.race.ideal_temperature
        planet.radiation = player.race.ideal_radiation
        # Good mineral concentrations
        planet.ironium = self.rng.randint(50, 100)
        planet.boranium = self.rng.randint(50, 100)
        planet.germanium = self.rng.randint(50, 100)
        # Starting infrastructure and stockpiles
        planet.mines = rules.HOMEWORLD_MINES
        planet.factories = rules.HOMEWORLD_FACTORIES
        planet.surface_ironium = rules.HOMEWORLD_SURFACE_MINERALS
        planet.surface_boranium = rules.HOMEWORLD_SURFACE_MINERALS
        planet.surface_germanium = rules.HOMEWORLD_SURFACE_MINERALS
        player.home_world_id = planet.id
        player.known_planets.add(planet.id)

    def generate_starting_fleet(
        self, fleet_id: int, player: Player, x: float, y: float
    ) -> Fleet:
        """Generate a starting scout fleet for a player."""
        ship = Ship(
            id=1,
            design_id=DEFAULT_SCOUT_DESIGN.id,
            fuel=DEFAULT_SCOUT_DESIGN.fuel_capacity,
        )
        fleet = Fleet(
            id=fleet_id,
            name=f"{player.race.name} Scout #1",
            owner_id=player.id,
            x=x,
            y=y,
            ships=[ship],
        )
        player.known_fleets.add(fleet.id)
        return fleet

    def assign_homeworlds(
        self, galaxy: Galaxy, players: List[Player], min_distance: float = 50.0
    ) -> List[int]:
        """Assign homeworlds to players, ensuring minimum distance between them.

        Returns list of assigned planet IDs.
        """
        available = list(galaxy.planets)
        self.rng.shuffle(available)

        assigned: List[int] = []
        for player in players:
            for planet in available:
                # Check distance from other homeworlds
                too_close = False
                for hw_id in assigned:
                    hw = galaxy.get_planet(hw_id)
                    if hw and planet.distance_to_planet(hw) < min_distance:
                        too_close = True
                        break

                if not too_close:
                    self.generate_homeworld(planet, player)
                    assigned.append(planet.id)
                    available.remove(planet)
                    break

        return assigned

    def create_default_race(self, name: str) -> Race:
        """Create a default race with standard traits."""
        return Race(
            name=name,
            scanner_bonus=0.0,
            ideal_gravity=50,
            ideal_temperature=50,
            ideal_radiation=50,
        )
