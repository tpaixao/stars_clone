"""Order types for player commands."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union, List


@dataclass
class MoveOrder:
    """Order a fleet to move to a destination."""

    type: str = "move"
    fleet_id: int = 0
    destination_x: float = 0.0
    destination_y: float = 0.0
    warp_speed: int = 6


@dataclass
class SplitFleetOrder:
    """Split ships from a fleet into a new fleet."""

    type: str = "split"
    fleet_id: int = 0
    ship_ids: List[int] = None
    new_fleet_name: str = ""

    def __post_init__(self):
        if self.ship_ids is None:
            self.ship_ids = []


@dataclass
class MergeFleetOrder:
    """Merge multiple fleets together."""

    type: str = "merge"
    fleet_ids: List[int] = None
    target_fleet_id: int = 0

    def __post_init__(self):
        if self.fleet_ids is None:
            self.fleet_ids = []


# Union type for all orders
Order = Union[MoveOrder, SplitFleetOrder, MergeFleetOrder]


@dataclass
class PlayerOrders:
    """Collection of orders from a player for a turn."""

    player_id: int
    turn: int
    orders: List[Order]
