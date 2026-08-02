"""Turn processing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List, Tuple

from ..models.events import GameEvent
from ..models.orders import (
    Order,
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
    PlayerOrders,
)
from ..models.battle import BATTLE_TACTICS, TARGET_PRIORITIES
from ..models.fleet import Fleet, Ship, Waypoint, WaypointTask
from ..models.player import RESEARCH_FIELDS, RELATION_STANCES
from ..models.production import ITEM_TYPES, TERRAFORM_ITEM_AXES
from . import (
    combat,
    economy,
    events as galactic_events,
    minefields,
    mining,
    packets,
    planetary,
    research,
    rules,
    scoring,
    shipyard,
    wormholes,
)
from .game import GameState
from .habitability import habitability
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
    events: List[GameEvent] = field(default_factory=list)


class TurnProcessor:
    """Processes game turns."""

    def __init__(self, game: GameState):
        self.game = game
        self.scanner = Scanner(game.ship_designs)
        # Move segments recorded by process_movement for the minefield phase.
        self._move_segments: List[Tuple[Fleet, float, float, float, float, int]] = []
        # Order handler registry: type -> (validate(order, player_id) -> error | None,
        #                                  execute(order, player_id) -> success message)
        self._handlers = {
            MoveOrder: (self.validate_move_order, self._exec_move),
            SplitFleetOrder: (self.validate_split_order, self._exec_split),
            MergeFleetOrder: (self.validate_merge_order, self._exec_merge),
            ColonizeOrder: (self.validate_colonize_order, self._exec_colonize),
            TransferCargoOrder: (self.validate_transfer_order, self._exec_transfer),
            TransferBetweenFleetsOrder: (
                self.validate_fleet_transfer_order,
                self._exec_fleet_transfer,
            ),
            LayMinesOrder: (self.validate_lay_mines_order, self._exec_lay_mines),
            RemoteMineOrder: (
                self.validate_remote_mine_order,
                self._exec_remote_mine,
            ),
            ScrapFleetOrder: (self.validate_scrap_order, self._exec_scrap),
            SendPacketOrder: (
                self.validate_send_packet_order,
                self._exec_send_packet,
            ),
            DetonateMinefieldsOrder: (
                self.validate_detonate_order,
                self._exec_detonate,
            ),
            GateJumpOrder: (self.validate_gate_jump_order, self._exec_gate_jump),
            InvadeOrder: (self.validate_invade_order, self._exec_invade),
            SetBattlePlanOrder: (
                self.validate_battle_plan_order,
                self._exec_battle_plan,
            ),
            SetRelationOrder: (self.validate_relation_order, self._exec_relation),
            SetProductionOrder: (self.validate_production_order, self._exec_production),
            SetResearchOrder: (self.validate_research_order, self._exec_research),
            CreateDesignOrder: (self.validate_create_design_order, self._exec_create_design),
            DeleteDesignOrder: (self.validate_delete_design_order, self._exec_delete_design),
        }

    def validate_move_order(self, order: MoveOrder, player_id: int) -> Optional[str]:
        """Validate a move order. Returns error message or None if valid.

        An empty waypoint list is legal: it cancels whatever route the fleet
        is already flying and leaves it holding position.
        """
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        for wp in order.waypoints:
            if wp.warp_speed < 1 or wp.warp_speed > 10:
                return "Warp speed must be between 1 and 10"
            if (
                wp.x < 0
                or wp.x > self.game.galaxy.width
                or wp.y < 0
                or wp.y > self.game.galaxy.height
            ):
                return "Waypoint outside galaxy bounds"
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

    def validate_colonize_order(
        self, order: ColonizeOrder, player_id: int
    ) -> Optional[str]:
        """Validate a colonize order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        planet = self.game.galaxy.get_planet(order.planet_id)
        if planet is None:
            return f"Planet {order.planet_id} not found"
        if planet.owner_id is not None:
            return f"{planet.name} is already inhabited"
        if fleet.distance_to(planet.x, planet.y) > 0.1:
            return f"Fleet {order.fleet_id} is not at {planet.name}"
        colonizer = self._find_colonizer(fleet)
        if colonizer is None:
            return "Fleet has no colony ship"
        if colonizer.cargo_colonists <= 0:
            return "Colony ship is not carrying colonists"
        player = self.game.get_player(player_id)
        if habitability(player.race, planet) < 1:
            return f"{planet.name} is not habitable for your race"
        return None

    def _find_colonizer(self, fleet: Fleet) -> Optional[Ship]:
        """Find a colonizer ship in the fleet (prefers one carrying colonists)."""
        candidates = [
            s
            for s in fleet.ships
            if self.game.ship_designs.get(s.design_id)
            and self.game.ship_designs[s.design_id].is_colonizer
        ]
        if not candidates:
            return None
        loaded = [s for s in candidates if s.cargo_colonists > 0]
        return loaded[0] if loaded else candidates[0]

    def validate_transfer_order(
        self, order: TransferCargoOrder, player_id: int
    ) -> Optional[str]:
        """Validate a cargo transfer order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        planet = self.game.galaxy.get_planet(order.planet_id)
        if planet is None:
            return f"Planet {order.planet_id} not found"
        if planet.owner_id != player_id:
            return f"{planet.name} is not owned by player"
        if fleet.distance_to(planet.x, planet.y) > 0.1:
            return f"Fleet {order.fleet_id} is not at {planet.name}"

        # Availability: positive = load from planet, negative = unload from fleet
        cargo = fleet.get_total_cargo()
        for amount, planet_stock, fleet_stock, label in (
            (order.ironium, planet.surface_ironium, cargo["ironium"], "ironium"),
            (order.boranium, planet.surface_boranium, cargo["boranium"], "boranium"),
            (order.germanium, planet.surface_germanium, cargo["germanium"], "germanium"),
            (order.colonists, planet.population, cargo["colonists"], "colonists"),
        ):
            if amount > 0 and amount > planet_stock:
                return f"Not enough {label} on {planet.name}"
            if amount < 0 and -amount > fleet_stock:
                return f"Not enough {label} aboard fleet"

        # Capacity check for the net load
        loaded_kt = (
            max(order.ironium, 0) + max(order.boranium, 0) + max(order.germanium, 0)
        )
        loaded_kt += -(-max(order.colonists, 0) // rules.COLONISTS_PER_KT)
        capacity = fleet.get_cargo_capacity(self.game.ship_designs)
        used = fleet.get_cargo_used(rules.COLONISTS_PER_KT)
        if used + loaded_kt > capacity:
            return "Not enough cargo space in fleet"
        return None

    def validate_lay_mines_order(
        self, order: LayMinesOrder, player_id: int
    ) -> Optional[str]:
        """Validate a lay-mines toggle order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        if order.active and minefields._fleet_mine_laying(self.game, fleet) <= 0:
            return "Fleet has no mine-laying ship"
        return None

    def _gate_open_to(self, planet, player_id: int) -> bool:
        """Whether a planet's stargate accepts this player's fleets.

        Own gates always; a friend's gate when its owner considers the
        jumper a friend (relations, M5).
        """
        if not planet.has_stargate or planet.owner_id is None:
            return False
        if planet.owner_id == player_id:
            return True
        owner = self.game.get_player(planet.owner_id)
        return owner is not None and owner.relation_to(player_id) == "friend"

    def validate_remote_mine_order(
        self, order: RemoteMineOrder, player_id: int
    ) -> Optional[str]:
        """Validate a remote-mining toggle."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        if order.active and fleet.get_mining_rate(self.game.ship_designs) <= 0:
            return "Fleet has no mining robots"
        return None

    def _exec_remote_mine(self, order: RemoteMineOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        fleet.remote_mining = order.active
        return "Remote mining" if order.active else "Stopped remote mining"

    def validate_scrap_order(
        self, order: ScrapFleetOrder, player_id: int
    ) -> Optional[str]:
        """Validate a fleet-scrapping order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        planet = self.game.galaxy.get_planet(order.planet_id)
        if planet is None:
            return f"Planet {order.planet_id} not found"
        if planet.owner_id != player_id:
            return f"{planet.name} is not owned by player"
        if fleet.distance_to(planet.x, planet.y) > 0.1:
            return f"Fleet {order.fleet_id} is not at {planet.name}"
        return None

    def _exec_scrap(self, order: ScrapFleetOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        planet = self.game.galaxy.get_planet(order.planet_id)
        return mining.scrap_fleet(self.game, fleet, planet)

    def validate_send_packet_order(
        self, order: SendPacketOrder, player_id: int
    ) -> Optional[str]:
        """Validate a mineral-packet launch."""
        source = self.game.galaxy.get_planet(order.planet_id)
        if source is None:
            return f"Planet {order.planet_id} not found"
        if source.owner_id != player_id:
            return f"{source.name} is not owned by player"
        if not source.has_mass_driver:
            return f"{source.name} has no mass driver"
        target = self.game.galaxy.get_planet(order.target_planet_id)
        if target is None:
            return f"Planet {order.target_planet_id} not found"
        if target.id == source.id:
            return "A packet needs a different target planet"
        for amount, stock, label in (
            (order.ironium, source.surface_ironium, "ironium"),
            (order.boranium, source.surface_boranium, "boranium"),
            (order.germanium, source.surface_germanium, "germanium"),
        ):
            if amount < 0:
                return f"Cannot send a negative amount of {label}"
            if amount > stock:
                return f"Not enough {label} on {source.name}"
        if (
            order.ironium + order.boranium + order.germanium
            < rules.PACKET_MIN_MASS
        ):
            return f"A packet must carry at least {rules.PACKET_MIN_MASS} kT"
        return None

    def _exec_send_packet(self, order: SendPacketOrder, player_id: int) -> str:
        source = self.game.galaxy.get_planet(order.planet_id)
        target = self.game.galaxy.get_planet(order.target_planet_id)
        packets.launch_packet(
            self.game,
            source,
            target,
            order.ironium,
            order.boranium,
            order.germanium,
        )
        return f"Packet launched from {source.name} at {target.name}"

    def validate_detonate_order(
        self, order: DetonateMinefieldsOrder, player_id: int
    ) -> Optional[str]:
        """Validate a minefield detonation (Space Demolition only)."""
        player = self.game.get_player(player_id)
        if player is None:
            return f"Player {player_id} not found"
        if player.race.prt != "SD":
            return "Only Space Demolition races can detonate their minefields"
        return None

    def _exec_detonate(self, order: DetonateMinefieldsOrder, player_id: int) -> str:
        blown = minefields.detonate_minefields(self.game, player_id)
        return f"Detonated {blown} mine field(s)"

    def _orbiting_stargate(self, fleet: Fleet, player_id: int):
        """The usable stargate planet the fleet is orbiting, or None."""
        for planet in self.game.galaxy.planets:
            if self._gate_open_to(planet, player_id) and fleet.distance_to(
                planet.x, planet.y
            ) <= 0.1:
                return planet
        return None

    def validate_gate_jump_order(
        self, order: GateJumpOrder, player_id: int
    ) -> Optional[str]:
        """Validate a stargate jump order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        source = self._orbiting_stargate(fleet, player_id)
        if source is None:
            return "Fleet is not orbiting a stargate open to you"
        target = self.game.galaxy.get_planet(order.target_planet_id)
        if target is None:
            return f"Planet {order.target_planet_id} not found"
        if target.id == source.id:
            return "Target stargate is the fleet's current location"
        if not self._gate_open_to(target, player_id):
            return f"{target.name} has no stargate open to you"
        if source.distance_to_planet(target) > rules.STARGATE_RANGE:
            return f"{target.name} is out of stargate range"
        return None

    def validate_invade_order(
        self, order: InvadeOrder, player_id: int
    ) -> Optional[str]:
        """Validate a ground-invasion order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        planet = self.game.galaxy.get_planet(order.planet_id)
        if planet is None:
            return f"Planet {order.planet_id} not found"
        if fleet.distance_to(planet.x, planet.y) > 0.1:
            return f"Fleet {order.fleet_id} is not at {planet.name}"
        if planet.owner_id is None or planet.population <= 0:
            return f"{planet.name} is uninhabited — colonize it instead"
        if planet.owner_id == player_id:
            return f"{planet.name} is already yours"
        player = self.game.get_player(player_id)
        if player and player.relation_to(planet.owner_id) != "enemy":
            return f"You are not at war with the owner of {planet.name}"
        if planet.starbase is not None:
            return f"{planet.name} is protected by a starbase"
        if order.colonists <= 0:
            return "Invasion needs at least one colonist"
        aboard = fleet.get_total_cargo()["colonists"]
        if order.colonists > aboard:
            return "Not enough colonists aboard fleet"
        return None

    def _exec_invade(self, order: InvadeOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        planet = self.game.galaxy.get_planet(order.planet_id)
        self._adjust_fleet_cargo(fleet, "cargo_colonists", -order.colonists)
        return planetary.resolve_invasion(
            self.game, planet, player_id, order.colonists
        )

    def validate_battle_plan_order(
        self, order: SetBattlePlanOrder, player_id: int
    ) -> Optional[str]:
        """Validate a battle-plan order."""
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if fleet.owner_id != player_id:
            return f"Fleet {order.fleet_id} not owned by player"
        if order.tactic not in BATTLE_TACTICS:
            return f"Unknown battle tactic: {order.tactic}"
        if order.primary_target not in TARGET_PRIORITIES:
            return f"Unknown target priority: {order.primary_target}"
        return None

    def _exec_battle_plan(self, order: SetBattlePlanOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        fleet.battle_plan.tactic = order.tactic
        fleet.battle_plan.primary_target = order.primary_target
        return (
            f"{fleet.name} battle plan: {order.tactic}, "
            f"target {order.primary_target}"
        )

    def validate_relation_order(
        self, order: SetRelationOrder, player_id: int
    ) -> Optional[str]:
        """Validate a diplomatic-stance order."""
        other = self.game.get_player(order.player_id)
        if other is None:
            return f"Player {order.player_id} not found"
        if other.id == player_id:
            return "Cannot set a relation toward yourself"
        if order.stance not in RELATION_STANCES:
            return f"Unknown stance: {order.stance}"
        return None

    def _exec_relation(self, order: SetRelationOrder, player_id: int) -> str:
        player = self.game.get_player(player_id)
        other = self.game.get_player(order.player_id)
        player.relations[order.player_id] = order.stance
        return f"Relation toward {other.name} set to {order.stance}"

    def validate_production_order(
        self, order: SetProductionOrder, player_id: int
    ) -> Optional[str]:
        """Validate a production queue order."""
        planet = self.game.galaxy.get_planet(order.planet_id)
        if planet is None:
            return f"Planet {order.planet_id} not found"
        if planet.owner_id != player_id:
            return f"{planet.name} is not owned by player"
        player = self.game.get_player(player_id)
        # A starbase item earlier in the queue satisfies later ships' dock
        # requirement (the queue builds it first).
        pending_dock = None
        for item in order.items:
            if item.item_type not in ITEM_TYPES:
                return f"Unknown production item type: {item.item_type}"
            if item.quantity < 1:
                return "Production quantity must be at least 1"
            if item.item_type == "ship":
                design = self.game.ship_designs.get(item.design_id)
                if design is None:
                    return f"Ship design {item.design_id} not found"
                if shipyard.is_starbase_design(design):
                    return f"{design.name} is a starbase design; queue it as a starbase"
                if not shipyard.can_build(player, design):
                    return f"Cannot build {design.name}: not owned or tech requirements not met"
                dock_ok = economy.dock_allows(self.game, planet, design)
                if not dock_ok and pending_dock is not None:
                    capacity = shipyard.dock_capacity_of(pending_dock)
                    dock_ok = capacity < 0 or (
                        capacity > 0 and design.mass <= capacity
                    )
                if not dock_ok:
                    return (
                        f"{planet.name} needs a starbase dock able to build "
                        f"{design.name}"
                    )
            if item.item_type == "starbase":
                design = self.game.ship_designs.get(item.design_id)
                if design is None:
                    return f"Starbase design {item.design_id} not found"
                if not shipyard.is_starbase_design(design):
                    return f"{design.name} is not a starbase design"
                if not shipyard.can_build(player, design):
                    return f"Cannot build {design.name}: not owned or tech requirements not met"
                pending_dock = design
            if item.item_type == "stargate":
                if not shipyard.meets_tech(player, rules.STARGATE_TECH):
                    return "Tech requirements not met for stargate"
                if planet.has_stargate:
                    return f"{planet.name} already has a stargate"
            if item.item_type == "mass_driver":
                if not shipyard.meets_tech(player, rules.MASS_DRIVER_TECH):
                    return "Tech requirements not met for mass driver"
                if planet.has_mass_driver:
                    return f"{planet.name} already has a mass driver"
            if item.item_type in TERRAFORM_ITEM_AXES:
                axis = TERRAFORM_ITEM_AXES[item.item_type]
                if economy.terraform_limit(player, axis) <= 0:
                    paired = rules.TERRAFORM_PAIRED_FIELD[axis]
                    return (
                        f"Terraforming {axis} requires biotechnology and "
                        f"{paired} research"
                    )
        return None

    def validate_research_order(
        self, order: SetResearchOrder, player_id: int
    ) -> Optional[str]:
        """Validate a research order."""
        if order.field not in RESEARCH_FIELDS:
            return f"Unknown research field: {order.field}"
        if not 0 <= order.budget_pct <= 100:
            return "Research budget must be between 0 and 100 percent"
        return None

    def validate_create_design_order(
        self, order: CreateDesignOrder, player_id: int
    ) -> Optional[str]:
        """Validate a create-design order via the shipyard rules."""
        player = self.game.get_player(player_id)
        if player is None:
            return f"Player {player_id} not found"
        errors = shipyard.validate_design(
            player, order.name, order.hull_id, order.slot_fills, self.game.ship_designs
        )
        if errors:
            return "; ".join(errors)
        return None

    def validate_delete_design_order(
        self, order: DeleteDesignOrder, player_id: int
    ) -> Optional[str]:
        """Validate a delete-design order."""
        design = self.game.ship_designs.get(order.design_id)
        if design is None:
            return f"Design {order.design_id} not found"
        if design.owner_id != player_id:
            return f"Design {design.name} is not owned by player"
        in_use = any(
            s.design_id == order.design_id for f in self.game.fleets for s in f.ships
        )
        if in_use:
            return f"Design {design.name} still has ships in service"
        queued = any(
            item.item_type == "ship" and item.design_id == order.design_id
            for p in self.game.galaxy.planets
            for item in p.production_queue
        )
        if queued:
            return f"Design {design.name} is still queued for production"
        return None

    def execute_move_order(self, order: MoveOrder) -> None:
        """Execute a move order: replace the fleet's route with the new one.

        A route of no waypoints clears the fleet's orders (it holds position).
        """
        fleet = self.game.get_fleet(order.fleet_id)
        if fleet:
            fleet.waypoints = [
                Waypoint(wp.x, wp.y, wp.warp_speed, task=wp.task)
                for wp in order.waypoints
            ]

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

    # --- Executor wrappers (uniform signature for the handler registry) ---

    def _exec_move(self, order: MoveOrder, player_id: int) -> str:
        self.execute_move_order(order)
        return "Move order accepted" if order.waypoints else "Route cleared"

    def _exec_split(self, order: SplitFleetOrder, player_id: int) -> str:
        self.execute_split_order(order, player_id)
        return "Fleet split"

    def _exec_merge(self, order: MergeFleetOrder, player_id: int) -> str:
        self.execute_merge_order(order)
        return "Fleets merged"

    def _exec_colonize(self, order: ColonizeOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        planet = self.game.galaxy.get_planet(order.planet_id)
        colonizer = self._find_colonizer(fleet)

        planet.owner_id = player_id
        planet.population = colonizer.cargo_colonists
        # Unload any minerals the colony ship carried
        planet.surface_ironium += colonizer.cargo_ironium
        planet.surface_boranium += colonizer.cargo_boranium
        planet.surface_germanium += colonizer.cargo_germanium

        # The colony ship is consumed
        fleet.ships.remove(colonizer)
        if not fleet.ships:
            self.game.remove_fleet(fleet.id)

        player = self.game.get_player(player_id)
        player.known_planets.add(planet.id)
        self.game.events.append(
            GameEvent(
                turn=self.game.turn,
                kind="colonized",
                text=f"Your colonists have settled {planet.name}.",
                player_id=player_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return f"Colonized {planet.name}"

    def _exec_lay_mines(self, order: LayMinesOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        fleet.laying_mines = order.active
        return "Laying mines" if order.active else "Stopped laying mines"

    def _exec_gate_jump(self, order: GateJumpOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        target = self.game.galaxy.get_planet(order.target_planet_id)
        fleet.x = target.x
        fleet.y = target.y
        fleet.waypoints.clear()
        self.game.events.append(
            GameEvent(
                turn=self.game.turn,
                kind="gate_jump",
                text=f"{fleet.name} jumped through the stargate to {target.name}.",
                player_id=player_id,
                x=target.x,
                y=target.y,
            )
        )
        return f"Jumped to {target.name}"

    def validate_fleet_transfer_order(
        self, order: TransferBetweenFleetsOrder, player_id: int
    ) -> Optional[str]:
        """Validate a fleet-to-fleet fuel/cargo transfer."""
        fleet = self.game.get_fleet(order.fleet_id)
        target = self.game.get_fleet(order.target_fleet_id)
        if fleet is None:
            return f"Fleet {order.fleet_id} not found"
        if target is None:
            return f"Fleet {order.target_fleet_id} not found"
        if fleet.id == target.id:
            return "Cannot transfer to the same fleet"
        if fleet.owner_id != player_id or target.owner_id != player_id:
            return "Both fleets must be owned by player"
        if fleet.distance_to(target.x, target.y) > 0.1:
            return "Fleets are not at the same location"

        # Positive = give to target, negative = take from target.
        giver_cargo = fleet.get_total_cargo()
        target_cargo = target.get_total_cargo()
        for amount, giver_stock, target_stock, label in (
            (order.ironium, giver_cargo["ironium"], target_cargo["ironium"], "ironium"),
            (order.boranium, giver_cargo["boranium"], target_cargo["boranium"], "boranium"),
            (order.germanium, giver_cargo["germanium"], target_cargo["germanium"], "germanium"),
            (order.colonists, giver_cargo["colonists"], target_cargo["colonists"], "colonists"),
        ):
            if amount > 0 and amount > giver_stock:
                return f"Not enough {label} aboard fleet"
            if amount < 0 and -amount > target_stock:
                return f"Not enough {label} aboard target fleet"

        if order.fuel > 0 and order.fuel > fleet.get_total_fuel():
            return "Not enough fuel aboard fleet"
        if order.fuel < 0 and -order.fuel > target.get_total_fuel():
            return "Not enough fuel aboard target fleet"

        # Cargo space on whichever side receives.
        for receiver, sign in ((target, 1), (fleet, -1)):
            incoming_kt = sum(
                amount * sign
                for amount in (order.ironium, order.boranium, order.germanium)
                if amount * sign > 0
            )
            if order.colonists * sign > 0:
                incoming_kt += -(
                    -(order.colonists * sign) // rules.COLONISTS_PER_KT
                )
            if incoming_kt <= 0:
                continue
            capacity = receiver.get_cargo_capacity(self.game.ship_designs)
            used = receiver.get_cargo_used(rules.COLONISTS_PER_KT)
            if used + incoming_kt > capacity:
                return "Not enough cargo space in receiving fleet"
        return None

    def _exec_fleet_transfer(
        self, order: TransferBetweenFleetsOrder, player_id: int
    ) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        target = self.game.get_fleet(order.target_fleet_id)

        for attr, amount in (
            ("cargo_ironium", order.ironium),
            ("cargo_boranium", order.boranium),
            ("cargo_germanium", order.germanium),
            ("cargo_colonists", order.colonists),
        ):
            self._adjust_fleet_cargo(fleet, attr, -amount)
            self._adjust_fleet_cargo(target, attr, amount)

        if order.fuel > 0:
            fleet.consume_fuel(order.fuel)
            overflow = target.add_fuel(order.fuel, self.game.ship_designs)
            fleet.add_fuel(overflow, self.game.ship_designs)
        elif order.fuel < 0:
            target.consume_fuel(-order.fuel)
            overflow = fleet.add_fuel(-order.fuel, self.game.ship_designs)
            target.add_fuel(overflow, self.game.ship_designs)

        return f"Transfer between {fleet.name} and {target.name} complete"

    def _exec_transfer(self, order: TransferCargoOrder, player_id: int) -> str:
        fleet = self.game.get_fleet(order.fleet_id)
        planet = self.game.galaxy.get_planet(order.planet_id)

        planet.surface_ironium -= order.ironium
        planet.surface_boranium -= order.boranium
        planet.surface_germanium -= order.germanium
        planet.population -= order.colonists
        self._adjust_fleet_cargo(fleet, "cargo_ironium", order.ironium)
        self._adjust_fleet_cargo(fleet, "cargo_boranium", order.boranium)
        self._adjust_fleet_cargo(fleet, "cargo_germanium", order.germanium)
        self._adjust_fleet_cargo(fleet, "cargo_colonists", order.colonists)
        return f"Cargo transferred at {planet.name}"

    def _adjust_fleet_cargo(self, fleet: Fleet, attr: str, amount: int) -> None:
        """Distribute a cargo delta across the fleet's ships.

        Loading fills ships with cargo capacity in order; unloading drains
        them in order. Validation has already guaranteed feasibility.
        """
        if amount == 0:
            return
        if amount > 0:
            remaining = amount
            for ship in fleet.ships:
                design = self.game.ship_designs.get(ship.design_id)
                if design is None or design.cargo_capacity <= 0:
                    continue
                used = (
                    ship.cargo_ironium
                    + ship.cargo_boranium
                    + ship.cargo_germanium
                    + -(-ship.cargo_colonists // rules.COLONISTS_PER_KT)
                )
                free_kt = design.cargo_capacity - used
                if free_kt <= 0:
                    continue
                if attr == "cargo_colonists":
                    take = min(remaining, free_kt * rules.COLONISTS_PER_KT)
                else:
                    take = min(remaining, free_kt)
                setattr(ship, attr, getattr(ship, attr) + take)
                remaining -= take
                if remaining <= 0:
                    return
        else:
            remaining = -amount
            for ship in fleet.ships:
                take = min(remaining, getattr(ship, attr))
                setattr(ship, attr, getattr(ship, attr) - take)
                remaining -= take
                if remaining <= 0:
                    return

    def _exec_production(self, order: SetProductionOrder, player_id: int) -> str:
        planet = self.game.galaxy.get_planet(order.planet_id)
        # Preserve work in progress when the head of the queue is unchanged;
        # otherwise refund the old head's already-paid minerals.
        if planet.production_queue:
            old_head = planet.production_queue[0]
            new_head = order.items[0] if order.items else None
            if (
                new_head is not None
                and old_head.item_type == new_head.item_type
                and old_head.design_id == new_head.design_id
            ):
                new_head.progress = old_head.progress
                new_head.minerals_paid = old_head.minerals_paid
            elif old_head.minerals_paid:
                _, ir, bo, ge = economy.item_unit_cost(
                    self.game, old_head.item_type, old_head.design_id
                )
                planet.surface_ironium += ir
                planet.surface_boranium += bo
                planet.surface_germanium += ge

        planet.production_queue = list(order.items)
        return f"Production queue updated for {planet.name}"

    def _exec_research(self, order: SetResearchOrder, player_id: int) -> str:
        player = self.game.get_player(player_id)
        player.research_field = order.field
        player.research_budget_pct = order.budget_pct
        return f"Research set to {order.field} at {order.budget_pct}%"

    def _exec_create_design(self, order: CreateDesignOrder, player_id: int) -> str:
        hull = shipyard.HULLS[order.hull_id]
        design = shipyard.compile_design(
            order.name.strip(),
            hull,
            order.slot_fills,
            design_id=self.game.allocate_design_id(),
            owner_id=player_id,
        )
        self.game.ship_designs[design.id] = design
        self.game.events.append(
            GameEvent(
                turn=self.game.turn,
                kind="design_created",
                text=f"New ship design commissioned: {design.name} ({hull.name} hull).",
                player_id=player_id,
            )
        )
        return f"Design {design.name} created"

    def _exec_delete_design(self, order: DeleteDesignOrder, player_id: int) -> str:
        design = self.game.ship_designs.pop(order.design_id)
        return f"Design {design.name} deleted"

    def process_orders(
        self, player_orders: PlayerOrders
    ) -> TurnResult:
        """Process all orders from a player via the handler registry."""
        results: List[OrderResult] = []

        for order in player_orders.orders:
            handler = self._handlers.get(type(order))
            if handler is None:
                results.append(OrderResult(False, f"Unknown order type: {type(order).__name__}", order))
                continue
            validate, execute = handler
            error = validate(order, player_orders.player_id)
            if error:
                results.append(OrderResult(False, error, order))
            else:
                message = execute(order, player_orders.player_id)
                results.append(OrderResult(True, message, order))

        return TurnResult(
            player_id=player_orders.player_id,
            turn=self.game.turn,
            order_results=results,
        )

    def process_movement(self) -> List[Tuple[Fleet, WaypointTask]]:
        """Advance each fleet along its route at warp² LY per turn.

        Each leg travels at its waypoint's warp, covering ``warp²`` LY per
        full turn (the original Stars! speed curve). A fleet that reaches a
        taskless waypoint with turn-time to spare continues down the route;
        reaching a waypoint that carries a task ends its movement for the
        turn (the task runs in :meth:`process_waypoint_tasks`). A fleet that
        cannot afford a stretch's fuel drifts as far as its tanks allow, then
        loses the rest of its route (a ``fuel_exhausted`` event fires).

        Returns the ``(fleet, task)`` pairs for task waypoints reached this
        turn. Every traveled stretch is recorded in ``self._move_segments``
        for the minefield phase.
        """
        arrivals: List[Tuple[Fleet, WaypointTask]] = []
        self._move_segments = []
        for fleet in self.game.fleets:
            if not fleet.is_moving():
                continue

            owner = self.game.get_player(fleet.owner_id)
            usage_multiplier = (
                rules.IFE_FUEL_FACTOR
                if owner and "IFE" in owner.race.lrts
                else 1.0
            )
            time_left = 1.0  # fraction of the turn still available
            while fleet.waypoints and time_left > 1e-9:
                wp = fleet.waypoints[0]
                distance = fleet.distance_to(wp.x, wp.y)
                speed = float(wp.warp_speed * wp.warp_speed)  # LY per turn
                if speed <= 0:
                    break
                reachable = speed * time_left
                travel = min(distance, reachable)
                start_x, start_y = fleet.x, fleet.y

                fuel_cost = fleet.get_fuel_cost(
                    travel,
                    wp.warp_speed,
                    self.game.ship_designs,
                    colonists_per_kt=rules.COLONISTS_PER_KT,
                    divisor=rules.FUEL_COST_DIVISOR,
                    usage_multiplier=usage_multiplier,
                )
                fuel_available = fleet.get_total_fuel()
                if fuel_cost > fuel_available:
                    # Drift as far as the tanks allow, then strand.
                    affordable = travel * (fuel_available / fuel_cost)
                    if affordable > 0 and distance > 0:
                        ratio = affordable / distance
                        fleet.x += (wp.x - fleet.x) * ratio
                        fleet.y += (wp.y - fleet.y) * ratio
                        fleet.consume_fuel(fuel_available)
                        self._move_segments.append(
                            (fleet, start_x, start_y, fleet.x, fleet.y, wp.warp_speed)
                        )
                    fleet.waypoints.clear()
                    self.game.events.append(
                        GameEvent(
                            turn=self.game.turn,
                            kind="fuel_exhausted",
                            text=f"{fleet.name} ran out of fuel and is adrift.",
                            player_id=fleet.owner_id,
                            x=fleet.x,
                            y=fleet.y,
                        )
                    )
                    break

                fleet.consume_fuel(fuel_cost)
                if travel >= distance - 1e-9:
                    # Arrive at the waypoint and pop it off the route.
                    fleet.x = wp.x
                    fleet.y = wp.y
                    fleet.waypoints.pop(0)
                    time_left -= distance / speed if speed > 0 else time_left
                    self._move_segments.append(
                        (fleet, start_x, start_y, fleet.x, fleet.y, wp.warp_speed)
                    )
                    if wp.task is not None:
                        arrivals.append((fleet, wp.task))
                        break  # stop to perform the task
                else:
                    # Partial progress toward the waypoint uses the whole turn.
                    ratio = travel / distance
                    fleet.x += (wp.x - fleet.x) * ratio
                    fleet.y += (wp.y - fleet.y) * ratio
                    time_left = 0.0
                    self._move_segments.append(
                        (fleet, start_x, start_y, fleet.x, fleet.y, wp.warp_speed)
                    )

        return arrivals

    def process_waypoint_tasks(
        self, arrivals: List[Tuple[Fleet, WaypointTask]]
    ) -> None:
        """Execute the tasks of waypoints reached this turn.

        Each task is replayed through the handler pair of the equivalent
        standalone order (so movement/economy/combat never learn about
        tasks). A task that no longer validates on arrival — e.g. the
        planet was colonized by a rival first — emits a
        ``waypoint_task_failed`` event so the player hears why, and leaves
        the fleet otherwise intact.
        """
        for fleet, task in arrivals:
            # The fleet may have been consumed by an earlier colonize task.
            if self.game.get_fleet(fleet.id) is None:
                continue
            if task.kind == "colonize":
                order = ColonizeOrder(
                    fleet_id=fleet.id, planet_id=task.planet_id
                )
                validate, execute = self.validate_colonize_order, self._exec_colonize
            elif task.kind == "transfer":
                order = TransferCargoOrder(
                    fleet_id=fleet.id,
                    planet_id=task.planet_id,
                    ironium=task.ironium,
                    boranium=task.boranium,
                    germanium=task.germanium,
                    colonists=task.colonists,
                )
                validate, execute = self.validate_transfer_order, self._exec_transfer
            elif task.kind == "invade":
                order = InvadeOrder(
                    fleet_id=fleet.id,
                    planet_id=task.planet_id,
                    colonists=task.colonists,
                )
                validate, execute = self.validate_invade_order, self._exec_invade
            elif task.kind == "remote_mine":
                # Switches mining on for the world just reached; the mining
                # phase runs later this turn, so the robots start digging
                # on arrival rather than a turn later.
                order = RemoteMineOrder(fleet_id=fleet.id, active=True)
                validate, execute = (
                    self.validate_remote_mine_order,
                    self._exec_remote_mine,
                )
            else:
                continue

            error = validate(order, fleet.owner_id)
            if error:
                self.game.events.append(
                    GameEvent(
                        turn=self.game.turn,
                        kind="waypoint_task_failed",
                        text=f"{fleet.name} could not {task.kind} on arrival: {error}",
                        player_id=fleet.owner_id,
                        x=fleet.x,
                        y=fleet.y,
                    )
                )
                continue
            message = execute(order, fleet.owner_id)
            if task.kind == "transfer":
                self.game.events.append(
                    GameEvent(
                        turn=self.game.turn,
                        kind="transfer",
                        text=message,
                        player_id=fleet.owner_id,
                        x=fleet.x,
                        y=fleet.y,
                    )
                )

    def process_refueling(self) -> None:
        """Fleets in orbit of a friendly planet refuel to capacity."""
        for fleet in self.game.fleets:
            for planet in self.game.galaxy.planets:
                if (
                    planet.owner_id == fleet.owner_id
                    and fleet.distance_to(planet.x, planet.y) <= 0.1
                ):
                    for ship in fleet.ships:
                        design = self.game.ship_designs.get(ship.design_id)
                        if design:
                            ship.fuel = design.fuel_capacity
                    break

    def process_economy(self) -> None:
        """Economy phase: mining, then research funding, then production.

        Each player's research budget percentage is skimmed off every
        planet's resource output before production spends the rest.
        """
        owned = [
            p
            for p in self.game.galaxy.planets
            if p.owner_id is not None and p.population > 0
        ]

        for planet in owned:
            owner = self.game.get_player(planet.owner_id)
            economy.process_mining(planet, owner.race if owner else None)

        # Research: skim budget off each planet's output, credit per player
        research_budgets = {p.id: 0 for p in self.game.players}
        production_funds = {}
        for planet in owned:
            player = self.game.get_player(planet.owner_id)
            if player is None:
                continue
            resources = economy.planet_resources(planet, player.race)
            to_research = resources * player.research_budget_pct // 100
            research_budgets[player.id] += to_research
            production_funds[planet.id] = resources - to_research

        for player in self.game.players:
            event = research.apply_research(
                player, research_budgets.get(player.id, 0), self.game.turn
            )
            if event:
                self.game.events.append(event)

        for planet in owned:
            funds = production_funds.get(planet.id, 0)
            if funds > 0 and planet.production_queue:
                economy.process_production(self.game, planet, funds)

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

    def process_repair(self) -> None:
        """Heal armor damage on stationary fleets and starbases.

        Rate depends on where the fleet sits: deep space < owned planet <
        owned planet with a starbase dock. Moving fleets don't repair.
        Starbases repair themselves at their own rate.
        """
        for fleet in self.game.fleets:
            if fleet.is_moving():
                continue
            rate = rules.REPAIR_RATE_SPACE
            for planet in self.game.galaxy.planets:
                if (
                    planet.owner_id == fleet.owner_id
                    and fleet.distance_to(planet.x, planet.y) <= 0.1
                ):
                    rate = (
                        rules.REPAIR_RATE_DOCK
                        if planet.starbase is not None
                        else rules.REPAIR_RATE_PLANET
                    )
                    break
            for ship in fleet.ships:
                if ship.damage <= 0:
                    continue
                design = self.game.ship_designs.get(ship.design_id)
                armor = design.armor if design else 1
                ship.damage -= min(ship.damage, max(1, int(armor * rate)))

        for planet in self.game.galaxy.planets:
            base = planet.starbase
            if base is None or base.damage <= 0:
                continue
            design = self.game.ship_designs.get(base.design_id)
            armor = design.armor if design else 1
            base.damage -= min(
                base.damage, max(1, int(armor * rules.REPAIR_RATE_STARBASE))
            )

    def update_scanning(self) -> None:
        """Update scanning/visibility for all players."""
        for player in self.game.players:
            scan_result = self.scanner.calculate_visibility(
                self.game.galaxy,
                self.game.fleets,
                player,
                self.game.minefields,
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
        2. Fleet movement (then free refuel at friendly planets, then any
           colonize/transfer/invade tasks on waypoints reached this turn,
           then ship repair, then minefield strikes/sweeping/laying/decay,
           then remote mining)
        3. Combat where hostile fleets share a location (starbases join)
        4. Bombardment of undefended enemy planets (blocked by a starbase)
        5. Economy: mining -> research funding -> production
        6. Population growth/death, then random events + Mystery Trader
        7. Public scoring, then the victory check (eliminations, the
           game's configured win conditions)
        8. Scanning / fog-of-war update
        9. Turn counter advance

        Repair runs BEFORE combat so damage taken last turn heals first;
        wounds from this turn's battles persist into the next.

        Each TurnResult carries the events relevant to that player
        (their own plus broadcasts).
        """
        self.game.events = []
        self.game.battles = []
        results = []

        # 1. Process orders from each player
        for player_orders in all_orders:
            result = self.process_orders(player_orders)
            results.append(result)

        # 2. Movement (then wormhole transits, free refuel at friendly
        # planets, then waypoint tasks)
        arrivals = self.process_movement()
        wormholes.process_wormhole_transits(
            self.game, [f.id for f, *_ in self._move_segments]
        )
        self.process_refueling()
        self.process_waypoint_tasks(arrivals)
        self.process_repair()

        # 2b. Minefields: strikes from this turn's movement, then sweeping,
        # laying, and decay (sweeping before laying so a fleet cannot clear
        # mines that were dropped after it arrived)
        minefields.process_mine_strikes(self.game, self._move_segments)
        minefields.process_mine_sweeping(self.game)
        minefields.process_mine_laying(self.game)
        minefields.process_mine_decay(self.game)

        # 2c. Remote mining: parked robot miners dig uninhabited worlds
        mining.process_remote_mining(self.game)

        # 2d. Mineral packets fly on and land (before combat, so a packet
        # strike softens a world in the same turn its escort arrives)
        packets.process_packets(self.game)

        # 2e. Unstable wormhole mouths wander
        wormholes.process_wormhole_drift(self.game)

        # 3. Combat
        combat.process_combat(self.game)

        # 4. Bombing (bomb-carrying fleets over undefended enemy planets)
        planetary.process_bombing(self.game)

        # 5. Economy (mining -> research -> production)
        self.process_economy()

        # 6. Population growth, then the galaxy's own doings (random
        # events and the Mystery Trader's wanderings)
        self.process_growth()
        galactic_events.process_random_events(self.game)
        galactic_events.process_mystery_trader(self.game)

        # 7. Public scores, then the victory check against them
        snapshot = scoring.record_scores(self.game)
        scoring.check_victory(self.game, snapshot)

        # 8. Scanning
        self.update_scanning()

        # 9. Advance turn
        self.advance_turn()

        # Bucket events per player (own + broadcast)
        for result in results:
            result.events = [
                e
                for e in self.game.events
                if e.player_id is None or e.player_id == result.player_id
            ]

        return results
