"""Order types for player commands."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Union, List, Optional

from .fleet import Waypoint
from .production import ProductionItem


@dataclass
class MoveOrder:
    """Order a fleet to follow a route of one or more waypoints."""

    type: str = "move"
    fleet_id: int = 0
    waypoints: List[Waypoint] = field(default_factory=list)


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


@dataclass
class ColonizeOrder:
    """Colonize an unowned planet with a co-located colony ship."""

    type: str = "colonize"
    fleet_id: int = 0
    planet_id: int = 0


@dataclass
class TransferCargoOrder:
    """Transfer cargo between a fleet and a co-located planet.

    Positive amounts load from planet to fleet; negative amounts unload.
    """

    type: str = "transfer"
    fleet_id: int = 0
    planet_id: int = 0
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0


@dataclass
class TransferBetweenFleetsOrder:
    """Move fuel and cargo between two co-located fleets of the same owner.

    Positive amounts flow from ``fleet_id`` to ``target_fleet_id``; negative
    amounts pull the other way. Transfers must fit what the giver carries
    and the receiver can hold.
    """

    type: str = "fleet_transfer"
    fleet_id: int = 0
    target_fleet_id: int = 0
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0
    fuel: int = 0


@dataclass
class LayMinesOrder:
    """Toggle a fleet's mine-laying mode.

    While ``active`` and the fleet is stationary, it deposits its mine-laying
    capacity into a minefield each turn until toggled off.
    """

    type: str = "lay_mines"
    fleet_id: int = 0
    active: bool = True


@dataclass
class RemoteMineOrder:
    """Toggle a fleet's remote-mining mode.

    While ``active`` and the fleet is stationary over an *uninhabited*
    planet, its mining robots dig ore onto that planet's surface each turn
    for a freighter to collect.
    """

    type: str = "remote_mine"
    fleet_id: int = 0
    active: bool = True


@dataclass
class SendPacketOrder:
    """Hurl surface minerals from an owned mass-driver planet at another."""

    type: str = "send_packet"
    planet_id: int = 0
    target_planet_id: int = 0
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0


@dataclass
class ScrapFleetOrder:
    """Scrap a fleet in orbit of an owned planet, recovering minerals."""

    type: str = "scrap"
    fleet_id: int = 0
    planet_id: int = 0


@dataclass
class DetonateMinefieldsOrder:
    """Detonate this player's own minefields (Space Demolition only).

    Every standard field the player owns blows at once, damaging fleets
    inside it and consuming the field.
    """

    type: str = "detonate_minefields"


@dataclass
class GateJumpOrder:
    """Instantly jump a fleet between two friendly stargate planets.

    The fleet must be orbiting an owned stargate planet; the target must be
    another owned stargate planet within range. No fuel cost.
    """

    type: str = "gate_jump"
    fleet_id: int = 0
    target_planet_id: int = 0


@dataclass
class InvadeOrder:
    """Drop colonists from a co-located fleet onto an enemy planet.

    The drop runs the ground-combat math: planetary defenses kill part of
    the landing force, then attackers trade against defenders at the
    ground-combat ratio. A starbase blocks invasion entirely.
    """

    type: str = "invade"
    fleet_id: int = 0
    planet_id: int = 0
    colonists: int = 0


@dataclass
class SetBattlePlanOrder:
    """Set a fleet's battle plan (tactic + target priority).

    The plan persists on the fleet until changed. Tactics/targets are
    validated against models.battle.BATTLE_TACTICS / TARGET_PRIORITIES.
    """

    type: str = "battle_plan"
    fleet_id: int = 0
    tactic: str = "attack"
    primary_target: str = "armed"


@dataclass
class SetRelationOrder:
    """Set this player's diplomatic stance toward another player.

    One-sided: combat still triggers if EITHER side considers the other an
    enemy, but friends' minefields and stargates become safe/usable.
    """

    type: str = "relation"
    player_id: int = 0  # the other player
    stance: str = "enemy"


@dataclass
class SetProductionOrder:
    """Replace a planet's entire production queue."""

    type: str = "production"
    planet_id: int = 0
    items: List[ProductionItem] = field(default_factory=list)


@dataclass
class SetResearchOrder:
    """Set the player's research field and budget."""

    type: str = "research"
    field: str = "construction"
    budget_pct: int = 15


@dataclass
class CreateDesignOrder:
    """Create a new ship design from a hull and per-slot component fills."""

    type: str = "create_design"
    name: str = ""
    hull_id: int = 0
    # Component id per hull slot index; None = slot left empty
    slot_fills: List[Optional[int]] = field(default_factory=list)


@dataclass
class DeleteDesignOrder:
    """Delete an owned ship design (only while no ships use it)."""

    type: str = "delete_design"
    design_id: int = 0


# Union type for all orders
Order = Union[
    MoveOrder,
    SplitFleetOrder,
    MergeFleetOrder,
    ColonizeOrder,
    TransferCargoOrder,
    TransferBetweenFleetsOrder,
    LayMinesOrder,
    RemoteMineOrder,
    SendPacketOrder,
    ScrapFleetOrder,
    DetonateMinefieldsOrder,
    GateJumpOrder,
    InvadeOrder,
    SetBattlePlanOrder,
    SetRelationOrder,
    SetProductionOrder,
    SetResearchOrder,
    CreateDesignOrder,
    DeleteDesignOrder,
]


@dataclass
class PlayerOrders:
    """Collection of orders from a player for a turn."""

    player_id: int
    turn: int
    orders: List[Order]
