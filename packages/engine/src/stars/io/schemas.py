"""JSON schema definitions and type helpers."""

from dataclasses import dataclass
from typing import Any


@dataclass
class GameSchema:
    """Schema definition for game.json."""

    # Top level keys
    TURN = "turn"
    GALAXY = "galaxy"
    PLAYERS = "players"
    FLEETS = "fleets"
    SHIP_DESIGNS = "ship_designs"
    NEXT_FLEET_ID = "next_fleet_id"
    NEXT_SHIP_ID = "next_ship_id"

    # Galaxy keys
    WIDTH = "width"
    HEIGHT = "height"
    PLANETS = "planets"

    # Planet keys
    PLANET_ID = "id"
    PLANET_NAME = "name"
    PLANET_X = "x"
    PLANET_Y = "y"
    PLANET_GRAVITY = "gravity"
    PLANET_TEMPERATURE = "temperature"
    PLANET_RADIATION = "radiation"
    PLANET_IRONIUM = "ironium"
    PLANET_BORANIUM = "boranium"
    PLANET_GERMANIUM = "germanium"
    PLANET_OWNER = "owner_id"
    PLANET_POPULATION = "population"

    # Fleet keys
    FLEET_ID = "id"
    FLEET_NAME = "name"
    FLEET_OWNER = "owner_id"
    FLEET_X = "x"
    FLEET_Y = "y"
    FLEET_SHIPS = "ships"
    FLEET_DEST_X = "destination_x"
    FLEET_DEST_Y = "destination_y"
    FLEET_WARP = "warp_speed"

    # Ship keys
    SHIP_ID = "id"
    SHIP_DESIGN = "design_id"
    SHIP_FUEL = "fuel"
    SHIP_CARGO_IRON = "cargo_ironium"
    SHIP_CARGO_BORA = "cargo_boranium"
    SHIP_CARGO_GERM = "cargo_germanium"
    SHIP_CARGO_COLON = "cargo_colonists"

    # Player keys
    PLAYER_ID = "id"
    PLAYER_NAME = "name"
    PLAYER_RACE = "race"
    PLAYER_HOMEWORLD = "home_world_id"
    PLAYER_KNOWN_PLANETS = "known_planets"
    PLAYER_KNOWN_FLEETS = "known_fleets"

    # Race keys
    RACE_NAME = "name"
    RACE_SCANNER_BONUS = "scanner_bonus"
    RACE_IDEAL_GRAV = "ideal_gravity"
    RACE_IDEAL_TEMP = "ideal_temperature"
    RACE_IDEAL_RAD = "ideal_radiation"

    # Ship design keys
    DESIGN_ID = "id"
    DESIGN_NAME = "name"
    DESIGN_FUEL_CAP = "fuel_capacity"
    DESIGN_SCANNER = "scanner_range"
    DESIGN_WARP_EFF = "warp_efficiency"


@dataclass
class OrdersSchema:
    """Schema definition for player orders."""

    PLAYER_ID = "player_id"
    TURN = "turn"
    ORDERS = "orders"

    # Order keys
    ORDER_TYPE = "type"
    ORDER_FLEET_ID = "fleet_id"
    ORDER_DEST_X = "destination_x"
    ORDER_DEST_Y = "destination_y"
    ORDER_WARP = "warp_speed"
    ORDER_SHIP_IDS = "ship_ids"
    ORDER_NEW_NAME = "new_fleet_name"
    ORDER_FLEET_IDS = "fleet_ids"
    ORDER_TARGET = "target_fleet_id"

    # Order types
    TYPE_MOVE = "move"
    TYPE_SPLIT = "split"
    TYPE_MERGE = "merge"


@dataclass
class TurnResultSchema:
    """Schema definition for turn result files."""

    PLAYER_ID = "player_id"
    TURN = "turn"
    MY_PLANETS = "my_planets"
    MY_FLEETS = "my_fleets"
    SCANNED_PLANETS = "scanned_planets"
    SCANNED_FLEETS = "scanned_fleets"
    ORDER_RESULTS = "order_results"

    # Order result keys
    RESULT_SUCCESS = "success"
    RESULT_MESSAGE = "message"
    RESULT_ORDER = "order"
