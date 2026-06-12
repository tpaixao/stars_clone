"""Turn processing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, List

from ..models.orders import Order, MoveOrder, SplitFleetOrder, MergeFleetOrder, PlayerOrders
from ..models.fleet import Fleet, Ship
from . import economy
from .game import GameState
from .scanner import Scanner


@dataclass
class OrderResult:
    """Result of processing an order."""

    success: bool
    message: str
    order: Order


@dataclass
class TurnResult:
    """Result of processing a turn for a player."""

    player_id: int
    turn: int
    order_results: List[OrderResult]


class TurnProcessor:
    """Processes game turns."""

    def __init__(self, game: GameState):
        self.game = game
        self.scanner = Scanner(game.ship_designs)

    def validate_move_order(self, order: MoveOrder, player_id: int) -> Optional[str]:
        """Validate a move order. Returns error message or None if valid."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        if order.warp_speed < 1 or order.warp_speed > 10:
            return "Warp speed must be between 1 and 10"
        if (
            order.destination_x < 0
            or order.destination_x > self.game.galaxy.width
            or order.destination_y < 0
            or order.destination_y > self.game.galaxy.height
        ):
            return "Destination outside galaxy bounds"
        return None

    def validate_split_order(
        self, order: SplitFleetOrder, player_id: int
    ) -> Optional[str]:
        """Validate a split fleet order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        if not order.ship_ids:
            return "No ships specified to split"
        fleet_ship_ids = {s.id for s in fleet.ships}
        for sid in order.ship_ids:
            if sid not in fleet_ship_ids:
                return f"Ship {sid} not in fleet"
        if len(order.ship_ids) >= len(fleet.ships):
            return "Cannot split all ships from fleet"
        return None

    def validate_merge_order(
        self, order: MergeFleetOrder, player_id: int
    ) -> Optional[str]:
        """Validate a merge fleet order."""
        if len(order.fleet_ids) < 2:
            return "Need at least 2 fleets to merge"
        if order.target_fleet_id not in order.fleet_ids:
            return "Target fleet must be in fleet list"

        target = self.game.get_fleet(order.target_fleet_id)
        if target is None:
            return f"Target fleet {order.target_fleet_id} not found"

        for fid in order.fleet_ids:
            fleet = self.game.get_fleet(fid)
            if fleet is None:
                return f"Fleet {fid} not found"
            if fleet.owner_id != player_id:
                return f"Fleet {fid} not owned by player"
            # Check same location
            if fleet.distance_to(target.x, target.y) > 0.1:
                return f"Fleet {fid} not at same location as target"
        return None

    def execute_move_order(self, order: MoveOrder) -> None:
        """Execute a move order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet:
            fleet.destination_x = order.destination_x
            fleet.destination_y = order.destination_y
            fleet.warp_speed = order.warp_speed

    def execute_split_order(self, order: SplitFleetOrder, player_id: int) -> None:
        """Execute a split fleet order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if not fleet:
            return

        # Remove ships from original fleet
        ships_to_move = [s for s in fleet.ships if s.id in order.ship_ids]
        fleet.ships = [s for s in fleet.ships if s.id not in order.ship_ids]

        # Create new fleet
        new_fleet = Fleet(
            id=self.game.allocate_fleet_id(),
            name=order.new_fleet_name or f"Fleet #{self.game.next_fleet_id - 1}",
            owner_id=player_id,
            x=fleet.x,
            y=fleet.y,
            ships=ships_to_move,
        )
        self.game.add_fleet(new_fleet)

        # Update player knowledge
        player = self.game.get_player(player_id)
        if player:
            player.known_fleets.add(new_fleet.id)

    def execute_merge_order(self, order: MergeFleetOrder) -> None:
        """Execute a merge fleet order."""
        target = self.game.get_fleet(order.target_fleet_id)
        if not target:
            return

        for fid in order.fleet_ids:
            if fid == order.target_fleet_id:
                continue
            fleet = self.game.get_fleet(fid)
            if fleet:
                # Move ships to target
                target.ships.extend(fleet.ships)
                # Remove merged fleet
                self.game.remove_fleet(fid)

    def process_orders(
        self, player_orders: PlayerOrders
    ) -> TurnResult:
        """Process all orders from a player."""
        results: List[OrderResult] = []

        for order in player_orders.orders:
            if isinstance(order, MoveOrder):
                error = self.validate_move_order(order, player_orders.player_id)
                if error:
                    results.append(OrderResult(False, error, order))
                else:
                    self.execute_move_order(order)
                    results.append(OrderResult(True, "Move order accepted", order))

            elif isinstance(order, SplitFleetOrder):
                error = self.validate_split_order(order, player_orders.player_id)
                if error:
                    results.append(OrderResult(False, error, order))
                else:
                    self.execute_split_order(order, player_orders.player_id)
                    results.append(OrderResult(True, "Fleet split", order))

            elif isinstance(order, MergeFleetOrder):
                error = self.validate_merge_order(order, player_orders.player_id)
                if error:
                    results.append(OrderResult(False, error, order))
                else:
                    self.execute_merge_order(order)
                    results.append(OrderResult(True, "Fleets merged", order))

        return TurnResult(
            player_id=player_orders.player_id,
            turn=self.game.turn,
            order_results=results,
        )

    def process_movement(self) -> None:
        """Process fleet movement for all fleets."""
        for fleet in self.game.fleets:
            if not fleet.is_moving():
                continue

            # Calculate distance to destination
            distance = fleet.distance_to(fleet.destination_x, fleet.destination_y)
            max_distance = float(fleet.warp_speed)  # LY per turn

            if distance <= max_distance:
                # Arrive at destination
                fuel_cost = fleet.get_fuel_cost(distance, fleet.warp_speed)
                fleet.consume_fuel(fuel_cost)
                fleet.x = fleet.destination_x
                fleet.y = fleet.destination_y
                fleet.destination_x = None
                fleet.destination_y = None
                fleet.warp_speed = 0
            else:
                # Move toward destination
                fuel_cost = fleet.get_fuel_cost(max_distance, fleet.warp_speed)
                if fuel_cost > fleet.get_total_fuel():
                    # Not enough fuel, stop
                    fleet.destination_x = None
                    fleet.destination_y = None
                    fleet.warp_speed = 0
                else:
                    fleet.consume_fuel(fuel_cost)
                    # Move proportionally toward destination
                    ratio = max_distance / distance
                    dx = fleet.destination_x - fleet.x
                    dy = fleet.destination_y - fleet.y
                    fleet.x += dx * ratio
                    fleet.y += dy * ratio

    def process_economy(self) -> None:
        """Mining phase: extract minerals on every owned, populated planet."""
        for planet in self.game.galaxy.planets:
            if planet.owner_id is not None and planet.population > 0:
                economy.process_mining(planet)

    def process_growth(self) -> None:
        """Population growth/death phase for every owned planet."""
        for planet in self.game.galaxy.planets:
            if planet.owner_id is None:
                continue
            player = self.game.get_player(planet.owner_id)
            if player is None:
                continue
            event = economy.grow_population(planet, player.race, self.game.turn)
            if event:
                self.game.events.append(event)

    def update_scanning(self) -> None:
        """Update scanning/visibility for all players."""
        for player in self.game.players:
            scan_result = self.scanner.calculate_visibility(
                self.game.galaxy,
                self.game.fleets,
                player,
            )
            self.scanner.update_player_knowledge(player, scan_result)

    def advance_turn(self) -> None:
        """Advance to the next turn."""
        self.game.turn += 1

    def process_full_turn(
        self, all_orders: List[PlayerOrders]
    ) -> List[TurnResult]:
        """Process a complete turn.

        Canonical phase order:
        1. Player orders (validated and applied per player, in player order)
        2. Fleet movement
        3. Economy: mining
        4. Population growth/death
        5. Scanning / fog-of-war update
        6. Turn counter advance
        """
        self.game.events = []
        results = []

        # 1. Process orders from each player
        for player_orders in all_orders:
            result = self.process_orders(player_orders)
            results.append(result)

        # 2. Movement
        self.process_movement()

        # 3. Economy (mining)
        self.process_economy()

        # 4. Population growth
        self.process_growth()

        # 5. Scanning
        self.update_scanning()

        # 6. Advance turn
        self.advance_turn()

        return results
