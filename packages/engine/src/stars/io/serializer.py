"""JSON serialization for game state and orders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models.galaxy import Galaxy, Planet
from ..models.fleet import Fleet, Ship, ShipDesign
from ..models.player import Player, Race
from ..models.orders import (
    Order,
    MoveOrder,
    SplitFleetOrder,
    MergeFleetOrder,
    PlayerOrders,
)
from ..engine.game import GameState
from ..engine.scanner import Scanner, ScanResult
from ..engine.turn import TurnResult, OrderResult


class Serializer:
    """Handles JSON serialization and deserialization."""

    # --- Planet ---

    def planet_to_dict(self, planet: Planet) -> Dict[str, Any]:
        """Convert a planet to a dictionary."""
        return {
            "id": planet.id,
            "name": planet.name,
            "x": planet.x,
            "y": planet.y,
            "gravity": planet.gravity,
            "temperature": planet.temperature,
            "radiation": planet.radiation,
            "ironium": planet.ironium,
            "boranium": planet.boranium,
            "germanium": planet.germanium,
            "owner_id": planet.owner_id,
            "population": planet.population,
        }

    def dict_to_planet(self, data: Dict[str, Any]) -> Planet:
        """Convert a dictionary to a planet."""
        return Planet(
            id=data["id"],
            name=data["name"],
            x=data["x"],
            y=data["y"],
            gravity=data["gravity"],
            temperature=data["temperature"],
            radiation=data["radiation"],
            ironium=data["ironium"],
            boranium=data["boranium"],
            germanium=data["germanium"],
            owner_id=data.get("owner_id"),
            population=data.get("population", 0),
        )

    # --- Galaxy ---

    def galaxy_to_dict(self, galaxy: Galaxy) -> Dict[str, Any]:
        """Convert a galaxy to a dictionary."""
        return {
            "width": galaxy.width,
            "height": galaxy.height,
            "planets": [self.planet_to_dict(p) for p in galaxy.planets],
        }

    def dict_to_galaxy(self, data: Dict[str, Any]) -> Galaxy:
        """Convert a dictionary to a galaxy."""
        return Galaxy(
            width=data["width"],
            height=data["height"],
            planets=[self.dict_to_planet(p) for p in data["planets"]],
        )

    # --- Ship ---

    def ship_to_dict(self, ship: Ship) -> Dict[str, Any]:
        """Convert a ship to a dictionary."""
        return {
            "id": ship.id,
            "design_id": ship.design_id,
            "fuel": ship.fuel,
            "cargo_ironium": ship.cargo_ironium,
            "cargo_boranium": ship.cargo_boranium,
            "cargo_germanium": ship.cargo_germanium,
            "cargo_colonists": ship.cargo_colonists,
        }

    def dict_to_ship(self, data: Dict[str, Any]) -> Ship:
        """Convert a dictionary to a ship."""
        return Ship(
            id=data["id"],
            design_id=data["design_id"],
            fuel=data.get("fuel", 100),
            cargo_ironium=data.get("cargo_ironium", 0),
            cargo_boranium=data.get("cargo_boranium", 0),
            cargo_germanium=data.get("cargo_germanium", 0),
            cargo_colonists=data.get("cargo_colonists", 0),
        )

    # --- Fleet ---

    def fleet_to_dict(self, fleet: Fleet) -> Dict[str, Any]:
        """Convert a fleet to a dictionary."""
        return {
            "id": fleet.id,
            "name": fleet.name,
            "owner_id": fleet.owner_id,
            "x": fleet.x,
            "y": fleet.y,
            "ships": [self.ship_to_dict(s) for s in fleet.ships],
            "destination_x": fleet.destination_x,
            "destination_y": fleet.destination_y,
            "warp_speed": fleet.warp_speed,
        }

    def dict_to_fleet(self, data: Dict[str, Any]) -> Fleet:
        """Convert a dictionary to a fleet."""
        return Fleet(
            id=data["id"],
            name=data["name"],
            owner_id=data["owner_id"],
            x=data["x"],
            y=data["y"],
            ships=[self.dict_to_ship(s) for s in data.get("ships", [])],
            destination_x=data.get("destination_x"),
            destination_y=data.get("destination_y"),
            warp_speed=data.get("warp_speed", 0),
        )

    # --- Race ---

    def race_to_dict(self, race: Race) -> Dict[str, Any]:
        """Convert a race to a dictionary."""
        return {
            "name": race.name,
            "scanner_bonus": race.scanner_bonus,
            "ideal_gravity": race.ideal_gravity,
            "ideal_temperature": race.ideal_temperature,
            "ideal_radiation": race.ideal_radiation,
        }

    def dict_to_race(self, data: Dict[str, Any]) -> Race:
        """Convert a dictionary to a race."""
        return Race(
            name=data["name"],
            scanner_bonus=data.get("scanner_bonus", 0.0),
            ideal_gravity=data.get("ideal_gravity", 50),
            ideal_temperature=data.get("ideal_temperature", 50),
            ideal_radiation=data.get("ideal_radiation", 50),
        )

    # --- Player ---

    def player_to_dict(self, player: Player) -> Dict[str, Any]:
        """Convert a player to a dictionary."""
        return {
            "id": player.id,
            "name": player.name,
            "race": self.race_to_dict(player.race),
            "home_world_id": player.home_world_id,
            "known_planets": list(player.known_planets),
            "known_fleets": list(player.known_fleets),
        }

    def dict_to_player(self, data: Dict[str, Any]) -> Player:
        """Convert a dictionary to a player."""
        return Player(
            id=data["id"],
            name=data["name"],
            race=self.dict_to_race(data["race"]),
            home_world_id=data.get("home_world_id"),
            known_planets=set(data.get("known_planets", [])),
            known_fleets=set(data.get("known_fleets", [])),
        )

    # --- Ship Design ---

    def design_to_dict(self, design: ShipDesign) -> Dict[str, Any]:
        """Convert a ship design to a dictionary."""
        return {
            "id": design.id,
            "name": design.name,
            "fuel_capacity": design.fuel_capacity,
            "scanner_range": design.scanner_range,
            "warp_efficiency": design.warp_efficiency,
        }

    def dict_to_design(self, data: Dict[str, Any]) -> ShipDesign:
        """Convert a dictionary to a ship design."""
        return ShipDesign(
            id=data["id"],
            name=data["name"],
            fuel_capacity=data.get("fuel_capacity", 100),
            scanner_range=data.get("scanner_range", 50.0),
            warp_efficiency=data.get("warp_efficiency", 1.0),
        )

    # --- Game State ---

    def game_to_dict(self, game: GameState) -> Dict[str, Any]:
        """Convert full game state to a dictionary."""
        return {
            "turn": game.turn,
            "galaxy": self.galaxy_to_dict(game.galaxy),
            "players": [self.player_to_dict(p) for p in game.players],
            "fleets": [self.fleet_to_dict(f) for f in game.fleets],
            "ship_designs": {
                str(k): self.design_to_dict(v)
                for k, v in game.ship_designs.items()
            },
            "next_fleet_id": game.next_fleet_id,
            "next_ship_id": game.next_ship_id,
        }

    def dict_to_game(self, data: Dict[str, Any]) -> GameState:
        """Convert a dictionary to game state."""
        return GameState(
            turn=data["turn"],
            galaxy=self.dict_to_galaxy(data["galaxy"]),
            players=[self.dict_to_player(p) for p in data["players"]],
            fleets=[self.dict_to_fleet(f) for f in data["fleets"]],
            ship_designs={
                int(k): self.dict_to_design(v)
                for k, v in data.get("ship_designs", {}).items()
            },
            next_fleet_id=data.get("next_fleet_id", 1),
            next_ship_id=data.get("next_ship_id", 1),
        )

    # --- Orders ---

    def order_to_dict(self, order: Order) -> Dict[str, Any]:
        """Convert an order to a dictionary."""
        if isinstance(order, MoveOrder):
            return {
                "type": "move",
                "fleet_id": order.fleet_id,
                "destination_x": order.destination_x,
                "destination_y": order.destination_y,
                "warp_speed": order.warp_speed,
            }
        elif isinstance(order, SplitFleetOrder):
            return {
                "type": "split",
                "fleet_id": order.fleet_id,
                "ship_ids": order.ship_ids,
                "new_fleet_name": order.new_fleet_name,
            }
        elif isinstance(order, MergeFleetOrder):
            return {
                "type": "merge",
                "fleet_ids": order.fleet_ids,
                "target_fleet_id": order.target_fleet_id,
            }
        else:
            raise ValueError(f"Unknown order type: {type(order)}")

    def dict_to_order(self, data: Dict[str, Any]) -> Order:
        """Convert a dictionary to an order."""
        order_type = data["type"]
        if order_type == "move":
            return MoveOrder(
                fleet_id=data["fleet_id"],
                destination_x=data["destination_x"],
                destination_y=data["destination_y"],
                warp_speed=data.get("warp_speed", 6),
            )
        elif order_type == "split":
            return SplitFleetOrder(
                fleet_id=data["fleet_id"],
                ship_ids=data.get("ship_ids", []),
                new_fleet_name=data.get("new_fleet_name", ""),
            )
        elif order_type == "merge":
            return MergeFleetOrder(
                fleet_ids=data.get("fleet_ids", []),
                target_fleet_id=data["target_fleet_id"],
            )
        else:
            raise ValueError(f"Unknown order type: {order_type}")

    def orders_to_dict(self, orders: PlayerOrders) -> Dict[str, Any]:
        """Convert player orders to a dictionary."""
        return {
            "player_id": orders.player_id,
            "turn": orders.turn,
            "orders": [self.order_to_dict(o) for o in orders.orders],
        }

    def dict_to_orders(self, data: Dict[str, Any]) -> PlayerOrders:
        """Convert a dictionary to player orders."""
        return PlayerOrders(
            player_id=data["player_id"],
            turn=data["turn"],
            orders=[self.dict_to_order(o) for o in data.get("orders", [])],
        )

    # --- Turn Results ---

    def turn_result_to_dict(
        self,
        game: GameState,
        player_id: int,
        scan_result: ScanResult,
        order_results: Optional[List[OrderResult]] = None,
    ) -> Dict[str, Any]:
        """Generate a player's view of the turn result."""
        my_planets = [p for p in scan_result.visible_planets if p.owner_id == player_id]
        my_fleets = [f for f in scan_result.visible_fleets if f.owner_id == player_id]
        scanned_planets = [
            p for p in scan_result.visible_planets if p.owner_id != player_id
        ]
        scanned_fleets = [
            f for f in scan_result.visible_fleets if f.owner_id != player_id
        ]

        result = {
            "player_id": player_id,
            "turn": game.turn,
            "my_planets": [self.planet_to_dict(p) for p in my_planets],
            "my_fleets": [self.fleet_to_dict(f) for f in my_fleets],
            "scanned_planets": [self.planet_to_dict(p) for p in scanned_planets],
            "scanned_fleets": [self.fleet_to_dict(f) for f in scanned_fleets],
        }

        if order_results:
            result["order_results"] = [
                {
                    "success": r.success,
                    "message": r.message,
                    "order": self.order_to_dict(r.order),
                }
                for r in order_results
            ]

        return result

    # --- File I/O ---

    def save_game(self, game: GameState, path: Path) -> None:
        """Save game state to a JSON file."""
        data = self.game_to_dict(game)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def load_game(self, path: Path) -> GameState:
        """Load game state from a JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self.dict_to_game(data)

    def save_orders(self, orders: PlayerOrders, path: Path) -> None:
        """Save player orders to a JSON file."""
        data = self.orders_to_dict(orders)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def load_orders(self, path: Path) -> PlayerOrders:
        """Load player orders from a JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self.dict_to_orders(data)

    def save_turn_result(
        self,
        game: GameState,
        player_id: int,
        scan_result: ScanResult,
        path: Path,
        order_results: Optional[List[OrderResult]] = None,
    ) -> None:
        """Save a player's turn result to a JSON file."""
        data = self.turn_result_to_dict(game, player_id, scan_result, order_results)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
