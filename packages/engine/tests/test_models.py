"""Tests for domain models."""


from stars.models.galaxy import Galaxy, Planet
from stars.models.fleet import Fleet, Ship, ShipDesign, Waypoint
from stars.models.player import Player, Race
from stars.models.orders import MoveOrder, SplitFleetOrder, MergeFleetOrder


class TestPlanet:
    """Tests for Planet model."""

    def test_distance_to(self):
        """Test distance calculation."""
        planet = Planet(
            id=1, name="Test", x=0, y=0,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
        )
        assert planet.distance_to(3, 4) == 5.0

    def test_distance_to_planet(self):
        """Test distance between planets."""
        p1 = Planet(
            id=1, name="A", x=0, y=0,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
        )
        p2 = Planet(
            id=2, name="B", x=6, y=8,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
        )
        assert p1.distance_to_planet(p2) == 10.0


class TestGalaxy:
    """Tests for Galaxy model."""

    def test_get_planet(self):
        """Test getting planet by ID."""
        planet = Planet(
            id=42, name="Test", x=10, y=20,
            gravity=50, temperature=50, radiation=50,
            ironium=50, boranium=50, germanium=50,
        )
        galaxy = Galaxy(width=100, height=100, planets=[planet])

        assert galaxy.get_planet(42) == planet
        assert galaxy.get_planet(999) is None

    def test_get_planets_in_range(self):
        """Test finding planets in range."""
        planets = [
            Planet(id=1, name="Near", x=5, y=5, gravity=50, temperature=50,
                   radiation=50, ironium=50, boranium=50, germanium=50),
            Planet(id=2, name="Far", x=50, y=50, gravity=50, temperature=50,
                   radiation=50, ironium=50, boranium=50, germanium=50),
        ]
        galaxy = Galaxy(width=100, height=100, planets=planets)

        in_range = galaxy.get_planets_in_range(0, 0, 10)
        assert len(in_range) == 1
        assert in_range[0].name == "Near"


class TestFleet:
    """Tests for Fleet model."""

    def test_is_moving(self):
        """Test movement detection."""
        fleet = Fleet(id=1, name="Test", owner_id=1, x=0, y=0)
        assert not fleet.is_moving()

        fleet.waypoints = [Waypoint(x=10, y=10, warp_speed=6)]
        assert fleet.is_moving()

    def test_fuel_cost(self):
        """Fuel = distance * usage[warp] * (mass + cargo kT) / divisor per ship."""
        curve = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
        designs = {
            1: ShipDesign(id=1, name="Light", mass=100, fuel_usage=curve),
            2: ShipDesign(
                id=2,
                name="Heavy",
                mass=400,
                fuel_usage=tuple(2 * u for u in curve),
            ),
        }
        fleet = Fleet(
            id=1, name="Test", owner_id=1, x=0, y=0,
            ships=[Ship(id=1, design_id=1)],
        )

        # 100 LY at warp 6: 100 * 60 * 100 / 25000 = 24
        assert fleet.get_fuel_cost(100, 6, designs) == 24
        # A second, heavier and thirstier ship pays its own way on top:
        # 100 * 120 * 400 / 25000 = 192 -> 216 total
        fleet.ships.append(Ship(id=2, design_id=2))
        assert fleet.get_fuel_cost(100, 6, designs) == 216

    def test_fuel_cost_counts_cargo_mass(self):
        curve = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
        designs = {1: ShipDesign(id=1, name="Freighter", mass=100, fuel_usage=curve)}
        fleet = Fleet(
            id=1, name="Test", owner_id=1, x=0, y=0,
            # 50 kT of minerals + 5000 colonists (50 kT) doubles the mass
            ships=[Ship(id=1, design_id=1, cargo_ironium=50, cargo_colonists=5000)],
        )
        assert fleet.get_fuel_cost(100, 6, designs) == 48

    def test_ramscoop_travels_free_at_low_warp(self):
        scoop = (0, 0, 0, 0, 35, 120, 175, 235, 360, 420)
        designs = {1: ShipDesign(id=1, name="Scoop", mass=100, fuel_usage=scoop)}
        fleet = Fleet(
            id=1, name="Test", owner_id=1, x=0, y=0,
            ships=[Ship(id=1, design_id=1)],
        )
        assert fleet.get_fuel_cost(100, 4, designs) == 0
        assert fleet.get_fuel_cost(100, 5, designs) > 0

    def test_consume_fuel(self):
        """Test fuel consumption across ships."""
        ships = [
            Ship(id=1, design_id=1, fuel=50),
            Ship(id=2, design_id=1, fuel=50),
        ]
        fleet = Fleet(id=1, name="Test", owner_id=1, x=0, y=0, ships=ships)

        fleet.consume_fuel(60)
        assert ships[0].fuel == 0
        assert ships[1].fuel == 40


class TestPlayer:
    """Tests for Player model."""

    def test_scanner_range_with_bonus(self):
        """Test scanner range calculation with race bonus."""
        race = Race(name="Scanners", scanner_bonus=10.0)
        player = Player(id=1, name="Test", race=race)

        assert player.get_scanner_range(50) == 60.0


class TestOrders:
    """Tests for Order models."""

    def test_move_order(self):
        """Test MoveOrder creation."""
        order = MoveOrder(
            fleet_id=1,
            waypoints=[Waypoint(x=100, y=200, warp_speed=8)],
        )
        assert order.type == "move"
        assert order.fleet_id == 1
        assert order.waypoints[0].warp_speed == 8

    def test_split_order_default_ship_ids(self):
        """Test SplitFleetOrder initializes ship_ids."""
        order = SplitFleetOrder(fleet_id=1, new_fleet_name="New")
        assert order.ship_ids == []

    def test_merge_order_default_fleet_ids(self):
        """Test MergeFleetOrder initializes fleet_ids."""
        order = MergeFleetOrder(target_fleet_id=1)
        assert order.fleet_ids == []
