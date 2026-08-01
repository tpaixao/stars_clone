"""JSON serialization for game state and orders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import random as _random

from ..models.battle import (
    BattleActionRecord,
    BattlePlan,
    BattleRecord,
    BattleRoundRecord,
    BattleTokenRecord,
)
from ..models.events import GameEvent
from ..models.galaxy import Galaxy, Planet
from ..models.fleet import Fleet, Ship, ShipDesign, Waypoint, WaypointTask, WeaponBattery
from ..models.minefield import Minefield
from ..models.packet import MineralPacket
from ..models.player import Player, Race, default_tech_levels, default_research_progress
from ..models.production import ProductionItem
from ..models.trader import MysteryTrader
from ..models.victory import ScoreEntry, ScoreSnapshot, VictoryConditions
from ..models.wormhole import Wormhole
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
from ..models.design import Component, Hull
from ..engine import shipyard
from ..engine.game import GameState
from ..engine.scanner import ScanResult
from ..engine.turn import OrderResult

# Version of the full-game save format emitted by game_to_dict. Saves written
# before this field existed load as version 1. Bump when a change needs a
# load-time migration (adding fields with defaults does not).
SAVE_SCHEMA_VERSION = 1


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
            "mines": planet.mines,
            "factories": planet.factories,
            "defenses": planet.defenses,
            "has_stargate": planet.has_stargate,
            "has_mass_driver": planet.has_mass_driver,
            "surface_ironium": planet.surface_ironium,
            "surface_boranium": planet.surface_boranium,
            "surface_germanium": planet.surface_germanium,
            "mined_ironium_total": planet.mined_ironium_total,
            "mined_boranium_total": planet.mined_boranium_total,
            "mined_germanium_total": planet.mined_germanium_total,
            "starbase": (
                self.ship_to_dict(planet.starbase)
                if planet.starbase is not None
                else None
            ),
            "production_queue": [
                self.production_item_to_dict(item) for item in planet.production_queue
            ],
            "original_gravity": planet.original_gravity,
            "original_temperature": planet.original_temperature,
            "original_radiation": planet.original_radiation,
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
            mines=data.get("mines", 0),
            factories=data.get("factories", 0),
            defenses=data.get("defenses", 0),
            has_stargate=data.get("has_stargate", False),
            has_mass_driver=data.get("has_mass_driver", False),
            surface_ironium=data.get("surface_ironium", 0),
            surface_boranium=data.get("surface_boranium", 0),
            surface_germanium=data.get("surface_germanium", 0),
            mined_ironium_total=data.get("mined_ironium_total", 0),
            mined_boranium_total=data.get("mined_boranium_total", 0),
            mined_germanium_total=data.get("mined_germanium_total", 0),
            starbase=(
                self.dict_to_ship(data["starbase"])
                if data.get("starbase")
                else None
            ),
            production_queue=[
                self.dict_to_production_item(d)
                for d in data.get("production_queue", [])
            ],
            original_gravity=data.get("original_gravity"),
            original_temperature=data.get("original_temperature"),
            original_radiation=data.get("original_radiation"),
        )

    # --- Production ---

    def production_item_to_dict(self, item: ProductionItem) -> Dict[str, Any]:
        """Convert a production queue item to a dictionary."""
        return {
            "item_type": item.item_type,
            "quantity": item.quantity,
            "design_id": item.design_id,
            "progress": item.progress,
            "minerals_paid": item.minerals_paid,
        }

    def dict_to_production_item(self, data: Dict[str, Any]) -> ProductionItem:
        """Convert a dictionary to a production queue item."""
        return ProductionItem(
            item_type=data["item_type"],
            quantity=data.get("quantity", 1),
            design_id=data.get("design_id"),
            progress=data.get("progress", 0),
            minerals_paid=data.get("minerals_paid", False),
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
            "damage": ship.damage,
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
            damage=data.get("damage", 0),
        )

    # --- Fleet ---

    def fleet_to_dict(self, fleet: Fleet) -> Dict[str, Any]:
        """Convert a fleet to a dictionary.

        Emits the canonical ``waypoints`` route plus the first leg as legacy
        ``destination_x/y``/``warp_speed`` scalars, so clients (and the bot)
        that only track a single destination keep working.
        """
        first = fleet.waypoints[0] if fleet.waypoints else None
        return {
            "id": fleet.id,
            "name": fleet.name,
            "owner_id": fleet.owner_id,
            "x": fleet.x,
            "y": fleet.y,
            "ships": [self.ship_to_dict(s) for s in fleet.ships],
            "waypoints": [self._waypoint_to_dict(w) for w in fleet.waypoints],
            "laying_mines": fleet.laying_mines,
            "remote_mining": fleet.remote_mining,
            "battle_plan": {
                "tactic": fleet.battle_plan.tactic,
                "primary_target": fleet.battle_plan.primary_target,
            },
            "destination_x": first.x if first else None,
            "destination_y": first.y if first else None,
            "warp_speed": first.warp_speed if first else 0,
        }

    def dict_to_fleet(self, data: Dict[str, Any]) -> Fleet:
        """Convert a dictionary to a fleet.

        Prefers the ``waypoints`` route; falls back to a single waypoint built
        from legacy ``destination_x/y`` so old saves still load.
        """
        return Fleet(
            id=data["id"],
            name=data["name"],
            owner_id=data["owner_id"],
            x=data["x"],
            y=data["y"],
            ships=[self.dict_to_ship(s) for s in data.get("ships", [])],
            waypoints=self._waypoints_from_dict(data),
            laying_mines=data.get("laying_mines", False),
            remote_mining=data.get("remote_mining", False),
            battle_plan=self._battle_plan_from_dict(data.get("battle_plan")),
        )

    @staticmethod
    def _battle_plan_from_dict(data: Optional[Dict[str, Any]]) -> BattlePlan:
        """Read a battle plan (pre-M5 dicts get the default plan)."""
        if not data:
            return BattlePlan()
        return BattlePlan(
            tactic=data.get("tactic", "attack"),
            primary_target=data.get("primary_target", "armed"),
        )

    @staticmethod
    def _waypoint_to_dict(w: Waypoint) -> Dict[str, Any]:
        """Serialize one waypoint, including its task only when present."""
        d: Dict[str, Any] = {"x": w.x, "y": w.y, "warp_speed": w.warp_speed}
        if w.task is not None:
            d["task"] = {
                "kind": w.task.kind,
                "planet_id": w.task.planet_id,
                "ironium": w.task.ironium,
                "boranium": w.task.boranium,
                "germanium": w.task.germanium,
                "colonists": w.task.colonists,
            }
        return d

    @staticmethod
    def _waypoint_from_dict(w: Dict[str, Any]) -> Waypoint:
        """Deserialize one waypoint dict, including an optional task."""
        task_data = w.get("task")
        task = None
        if task_data is not None:
            task = WaypointTask(
                kind=task_data["kind"],
                planet_id=task_data.get("planet_id", 0),
                ironium=task_data.get("ironium", 0),
                boranium=task_data.get("boranium", 0),
                germanium=task_data.get("germanium", 0),
                colonists=task_data.get("colonists", 0),
            )
        return Waypoint(w["x"], w["y"], w.get("warp_speed", 6), task=task)

    @classmethod
    def _waypoints_from_dict(cls, data: Dict[str, Any]) -> List[Waypoint]:
        """Read a route from a dict (canonical waypoints, else legacy scalars)."""
        wps = data.get("waypoints")
        if wps:
            return [cls._waypoint_from_dict(w) for w in wps]
        if data.get("destination_x") is not None:
            return [
                Waypoint(
                    data["destination_x"],
                    data["destination_y"],
                    data.get("warp_speed") or 6,
                )
            ]
        return []

    # --- Race ---

    def race_to_dict(self, race: Race) -> Dict[str, Any]:
        """Convert a race to a dictionary."""
        return {
            "name": race.name,
            "scanner_bonus": race.scanner_bonus,
            "ideal_gravity": race.ideal_gravity,
            "gravity_low": race.gravity_low,
            "gravity_high": race.gravity_high,
            "ideal_temperature": race.ideal_temperature,
            "temperature_low": race.temperature_low,
            "temperature_high": race.temperature_high,
            "ideal_radiation": race.ideal_radiation,
            "radiation_low": race.radiation_low,
            "radiation_high": race.radiation_high,
            "immunities": sorted(race.immunities),
            "growth_rate": race.growth_rate,
            "colonists_per_resource": race.colonists_per_resource,
            "colonists_per_factory": race.colonists_per_factory,
            "factory_output": race.factory_output,
            "colonists_per_mine": race.colonists_per_mine,
            "mine_output": race.mine_output,
            "research_cost_multipliers": dict(race.research_cost_multipliers),
            "prt": race.prt,
            "lrts": sorted(race.lrts),
        }

    def dict_to_race(self, data: Dict[str, Any]) -> Race:
        """Convert a dictionary to a race (pre-wizard dicts get defaults)."""
        return Race(
            name=data["name"],
            scanner_bonus=data.get("scanner_bonus", 0.0),
            ideal_gravity=data.get("ideal_gravity", 50),
            gravity_low=data.get("gravity_low", 0),
            gravity_high=data.get("gravity_high", 100),
            ideal_temperature=data.get("ideal_temperature", 50),
            temperature_low=data.get("temperature_low", 0),
            temperature_high=data.get("temperature_high", 100),
            ideal_radiation=data.get("ideal_radiation", 50),
            radiation_low=data.get("radiation_low", 0),
            radiation_high=data.get("radiation_high", 100),
            immunities=set(data.get("immunities", [])),
            growth_rate=data.get("growth_rate", 0.10),
            colonists_per_resource=data.get("colonists_per_resource", 1000),
            colonists_per_factory=data.get("colonists_per_factory", 2500),
            factory_output=data.get("factory_output", 1),
            colonists_per_mine=data.get("colonists_per_mine", 1000),
            mine_output=data.get("mine_output", 1.0),
            research_cost_multipliers=dict(
                data.get("research_cost_multipliers", {})
            ),
            prt=data.get("prt", "JOAT"),
            lrts=set(data.get("lrts", [])),
        )

    # --- Player ---

    def player_to_dict(self, player: Player) -> Dict[str, Any]:
        """Convert a player to a dictionary."""
        return {
            "id": player.id,
            "name": player.name,
            "race": self.race_to_dict(player.race),
            "home_world_id": player.home_world_id,
            "known_planets": sorted(player.known_planets),
            "known_fleets": sorted(player.known_fleets),
            "known_enemy_designs": sorted(player.known_enemy_designs),
            "tech_levels": player.tech_levels,
            "research_field": player.research_field,
            "research_budget_pct": player.research_budget_pct,
            "research_progress": player.research_progress,
            "eliminated": player.eliminated,
            # JSON object keys are strings; dict_to_player restores int keys
            "relations": {str(k): v for k, v in sorted(player.relations.items())},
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
            known_enemy_designs=set(data.get("known_enemy_designs", [])),
            # Merge over the defaults so saves from before a research field
            # existed (e.g. pre-energy/biotechnology) load with it at 0.
            tech_levels={
                **default_tech_levels(),
                **(data.get("tech_levels") or {}),
            },
            research_field=data.get("research_field", "construction"),
            research_budget_pct=data.get("research_budget_pct", 15),
            research_progress={
                **default_research_progress(),
                **(data.get("research_progress") or {}),
            },
            eliminated=data.get("eliminated", False),
            relations={
                int(k): v for k, v in (data.get("relations") or {}).items()
            },
        )

    # --- Ship Design ---

    def design_to_dict(self, design: ShipDesign) -> Dict[str, Any]:
        """Convert a ship design to a dictionary."""
        return {
            "id": design.id,
            "name": design.name,
            "owner_id": design.owner_id,
            "hull_id": design.hull_id,
            "slot_fills": list(design.slot_fills),
            "fuel_capacity": design.fuel_capacity,
            "scanner_range": design.scanner_range,
            "warp_efficiency": design.warp_efficiency,
            "mass": design.mass,
            "fuel_usage": list(design.fuel_usage),
            "beam_attack": design.beam_attack,
            "torpedo_attack": design.torpedo_attack,
            "torpedo_accuracy": design.torpedo_accuracy,
            "computer_bonus": design.computer_bonus,
            "jammer_penalty": design.jammer_penalty,
            "penetrating_range": design.penetrating_range,
            "cloak": design.cloak,
            "tachyon": design.tachyon,
            "initiative": design.initiative,
            "weapons": [
                {
                    "kind": w.kind,
                    "range": w.range,
                    "attack": w.attack,
                    "accuracy": w.accuracy,
                }
                for w in design.weapons
            ],
            "armor": design.armor,
            "shields": design.shields,
            "cargo_capacity": design.cargo_capacity,
            "is_colonizer": design.is_colonizer,
            "mine_laying": design.mine_laying,
            "mine_type": design.mine_type,
            "mining_rate": design.mining_rate,
            "bomb_kill_pct": design.bomb_kill_pct,
            "bomb_smart_pct": design.bomb_smart_pct,
            "bomb_min_kill": design.bomb_min_kill,
            "bomb_installations": design.bomb_installations,
            "cost_resources": design.cost_resources,
            "cost_ironium": design.cost_ironium,
            "cost_boranium": design.cost_boranium,
            "cost_germanium": design.cost_germanium,
            "tech_requirements": design.tech_requirements,
        }

    def dict_to_design(self, data: Dict[str, Any]) -> ShipDesign:
        """Convert a dictionary to a ship design.

        Pre-designer dicts (no ``hull_id``) deserialize as legacy aggregate
        designs: ``attack`` becomes beam attack and ``hit_points`` armor.
        Pre-mass dicts get mass/fuel_usage rebuilt from the recipe catalogs.
        """
        if "mass" in data:
            mass = data["mass"]
            fuel_usage = tuple(data.get("fuel_usage") or ())
        else:
            mass, fuel_usage = shipyard.physical_stats(
                data.get("hull_id"), list(data.get("slot_fills", []))
            )
        return ShipDesign(
            id=data["id"],
            name=data["name"],
            owner_id=data.get("owner_id"),
            hull_id=data.get("hull_id"),
            slot_fills=list(data.get("slot_fills", [])),
            fuel_capacity=data.get("fuel_capacity", 100),
            scanner_range=data.get("scanner_range", 50.0),
            warp_efficiency=data.get("warp_efficiency", 1.0),
            mass=mass,
            fuel_usage=fuel_usage,
            beam_attack=data.get("beam_attack", data.get("attack", 0)),
            torpedo_attack=data.get("torpedo_attack", 0),
            torpedo_accuracy=data.get("torpedo_accuracy", 0.0),
            computer_bonus=data.get("computer_bonus", 0.0),
            jammer_penalty=data.get("jammer_penalty", 0.0),
            penetrating_range=data.get("penetrating_range", 0.0),
            cloak=data.get("cloak", 0.0),
            tachyon=data.get("tachyon", 0.0),
            initiative=data.get("initiative", 0),
            # Pre-M5 dicts have no weapons list; ShipDesign.batteries()
            # backfills from the beam/torpedo aggregates at combat time.
            weapons=[
                WeaponBattery(
                    kind=w["kind"],
                    range=w.get("range", 0),
                    attack=w.get("attack", 0),
                    accuracy=w.get("accuracy", 0.0),
                )
                for w in data.get("weapons", [])
            ],
            armor=data.get("armor", data.get("hit_points", 20)),
            shields=data.get("shields", 0),
            cargo_capacity=data.get("cargo_capacity", 0),
            is_colonizer=data.get("is_colonizer", False),
            mine_laying=data.get("mine_laying", 0),
            mine_type=data.get("mine_type", "standard"),
            mining_rate=data.get("mining_rate", 0),
            bomb_kill_pct=data.get("bomb_kill_pct", 0.0),
            bomb_smart_pct=data.get("bomb_smart_pct", 0.0),
            bomb_min_kill=data.get("bomb_min_kill", 0),
            bomb_installations=data.get("bomb_installations", 0),
            cost_resources=data.get("cost_resources", 20),
            cost_ironium=data.get("cost_ironium", 0),
            cost_boranium=data.get("cost_boranium", 0),
            cost_germanium=data.get("cost_germanium", 0),
            tech_requirements=data.get("tech_requirements", {}),
        )

    # --- Hulls / components (designer catalogs, view-only) ---

    def hull_to_dict(self, hull: Hull) -> Dict[str, Any]:
        """Convert a hull to a dictionary."""
        return {
            "id": hull.id,
            "name": hull.name,
            "base_armor": hull.base_armor,
            "base_fuel": hull.base_fuel,
            "base_scanner": hull.base_scanner,
            "mass": hull.mass,
            "slots": list(hull.slots),
            "cost_resources": hull.cost_resources,
            "cost_ironium": hull.cost_ironium,
            "cost_boranium": hull.cost_boranium,
            "cost_germanium": hull.cost_germanium,
            "tech_requirements": hull.tech_requirements,
            "requires_colonization_module": hull.requires_colonization_module,
            "is_starbase": hull.is_starbase,
            "dock_capacity": hull.dock_capacity,
            "initiative": hull.initiative,
        }

    def component_to_dict(self, comp: Component) -> Dict[str, Any]:
        """Convert a component to a dictionary."""
        return {
            "id": comp.id,
            "name": comp.name,
            "slot": comp.slot,
            "cost_resources": comp.cost_resources,
            "cost_ironium": comp.cost_ironium,
            "cost_boranium": comp.cost_boranium,
            "cost_germanium": comp.cost_germanium,
            "tech_requirements": comp.tech_requirements,
            "mass": comp.mass,
            "warp_efficiency": comp.warp_efficiency,
            "fuel_bonus": comp.fuel_bonus,
            "fuel_usage": list(comp.fuel_usage),
            "kind": comp.kind,
            "attack": comp.attack,
            "accuracy": comp.accuracy,
            "range": comp.range,
            "initiative": comp.initiative,
            "armor": comp.armor,
            "shield": comp.shield,
            "scanner_range": comp.scanner_range,
            "computer_bonus": comp.computer_bonus,
            "jammer_penalty": comp.jammer_penalty,
            "penetrating_range": comp.penetrating_range,
            "cloak": comp.cloak,
            "tachyon": comp.tachyon,
            "cargo": comp.cargo,
            "is_colonizer": comp.is_colonizer,
            "mine_laying": comp.mine_laying,
            "mine_type": comp.mine_type,
            "mining_rate": comp.mining_rate,
            "bomb_kill_pct": comp.bomb_kill_pct,
            "bomb_min_kill": comp.bomb_min_kill,
            "bomb_installations": comp.bomb_installations,
            "bomb_smart": comp.bomb_smart,
        }

    # --- Battles (structured per-round battle log) ---

    def battle_to_dict(self, battle: BattleRecord) -> Dict[str, Any]:
        """Convert a battle record to a dictionary."""
        return {
            "id": battle.id,
            "turn": battle.turn,
            "x": battle.x,
            "y": battle.y,
            "planet_id": battle.planet_id,
            "tokens": [
                {
                    "token_id": t.token_id,
                    "owner_id": t.owner_id,
                    "fleet_id": t.fleet_id,
                    "fleet_name": t.fleet_name,
                    "design_id": t.design_id,
                    "design_name": t.design_name,
                    "initiative": t.initiative,
                    "is_starbase": t.is_starbase,
                    "count_start": t.count_start,
                    "count_end": t.count_end,
                    "fled": t.fled,
                }
                for t in battle.tokens
            ],
            "rounds": [
                {
                    "round": r.round,
                    "range": r.range,
                    "actions": [
                        {
                            "kind": a.kind,
                            "token_id": a.token_id,
                            "target_id": a.target_id,
                            "weapon": a.weapon,
                            "range": a.range,
                            "accuracy": a.accuracy,
                            "damage_shields": a.damage_shields,
                            "damage_armor": a.damage_armor,
                            "ships_destroyed": a.ships_destroyed,
                        }
                        for a in r.actions
                    ],
                }
                for r in battle.rounds
            ],
        }

    def dict_to_battle(self, data: Dict[str, Any]) -> BattleRecord:
        """Convert a dictionary to a battle record."""
        return BattleRecord(
            id=data["id"],
            turn=data["turn"],
            x=data["x"],
            y=data["y"],
            planet_id=data.get("planet_id"),
            tokens=[
                BattleTokenRecord(
                    token_id=t["token_id"],
                    owner_id=t["owner_id"],
                    fleet_id=t["fleet_id"],
                    fleet_name=t.get("fleet_name", ""),
                    design_id=t["design_id"],
                    design_name=t.get("design_name", ""),
                    initiative=t.get("initiative", 0),
                    is_starbase=t.get("is_starbase", False),
                    count_start=t.get("count_start", 0),
                    count_end=t.get("count_end", 0),
                    fled=t.get("fled", False),
                )
                for t in data.get("tokens", [])
            ],
            rounds=[
                BattleRoundRecord(
                    round=r["round"],
                    range=r.get("range", 0),
                    actions=[
                        BattleActionRecord(
                            kind=a["kind"],
                            token_id=a["token_id"],
                            target_id=a.get("target_id"),
                            weapon=a.get("weapon", ""),
                            range=a.get("range", 0),
                            accuracy=a.get("accuracy", 0.0),
                            damage_shields=a.get("damage_shields", 0),
                            damage_armor=a.get("damage_armor", 0),
                            ships_destroyed=a.get("ships_destroyed", 0),
                        )
                        for a in r.get("actions", [])
                    ],
                )
                for r in data.get("rounds", [])
            ],
        )

    # --- Minefields ---

    def minefield_to_dict(self, minefield: Minefield) -> Dict[str, Any]:
        """Convert a minefield to a dictionary."""
        return {
            "id": minefield.id,
            "owner_id": minefield.owner_id,
            "x": minefield.x,
            "y": minefield.y,
            "num_mines": minefield.num_mines,
            "kind": minefield.kind,
        }

    def dict_to_minefield(self, data: Dict[str, Any]) -> Minefield:
        """Convert a dictionary to a minefield."""
        return Minefield(
            id=data["id"],
            owner_id=data["owner_id"],
            x=data["x"],
            y=data["y"],
            num_mines=data["num_mines"],
            kind=data.get("kind", "standard"),
        )

    # --- Packets, wormholes, the trader (M8) ---

    def packet_to_dict(self, packet: MineralPacket) -> Dict[str, Any]:
        """Convert a mineral packet to a dictionary."""
        return {
            "id": packet.id,
            "owner_id": packet.owner_id,
            "x": packet.x,
            "y": packet.y,
            "target_planet_id": packet.target_planet_id,
            "warp": packet.warp,
            "ironium": packet.ironium,
            "boranium": packet.boranium,
            "germanium": packet.germanium,
        }

    def dict_to_packet(self, data: Dict[str, Any]) -> MineralPacket:
        """Convert a dictionary to a mineral packet."""
        return MineralPacket(
            id=data["id"],
            owner_id=data["owner_id"],
            x=data["x"],
            y=data["y"],
            target_planet_id=data["target_planet_id"],
            warp=data.get("warp", 5),
            ironium=data.get("ironium", 0),
            boranium=data.get("boranium", 0),
            germanium=data.get("germanium", 0),
        )

    def wormhole_to_dict(self, hole: Wormhole) -> Dict[str, Any]:
        """Convert a wormhole mouth to a dictionary."""
        return {
            "id": hole.id,
            "partner_id": hole.partner_id,
            "x": hole.x,
            "y": hole.y,
            "stability": hole.stability,
        }

    def dict_to_wormhole(self, data: Dict[str, Any]) -> Wormhole:
        """Convert a dictionary to a wormhole mouth."""
        return Wormhole(
            id=data["id"],
            partner_id=data["partner_id"],
            x=data["x"],
            y=data["y"],
            stability=data.get("stability", "stable"),
        )

    def trader_to_dict(self, trader: MysteryTrader) -> Dict[str, Any]:
        """Convert the Mystery Trader to a dictionary."""
        return {
            "x": trader.x,
            "y": trader.y,
            "destination_x": trader.destination_x,
            "destination_y": trader.destination_y,
        }

    def dict_to_trader(self, data: Dict[str, Any]) -> MysteryTrader:
        """Convert a dictionary to the Mystery Trader."""
        return MysteryTrader(
            x=data["x"],
            y=data["y"],
            destination_x=data["destination_x"],
            destination_y=data["destination_y"],
        )

    # --- Victory conditions & scores (M8) ---

    def victory_to_dict(self, conditions: VictoryConditions) -> Dict[str, Any]:
        """Convert victory conditions to a dictionary."""
        return {
            "planet_fraction": conditions.planet_fraction,
            "planet_fraction_enabled": conditions.planet_fraction_enabled,
            "tech_level": conditions.tech_level,
            "tech_fields": conditions.tech_fields,
            "tech_enabled": conditions.tech_enabled,
            "score": conditions.score,
            "score_enabled": conditions.score_enabled,
            "exceed_second_fraction": conditions.exceed_second_fraction,
            "exceed_second_enabled": conditions.exceed_second_enabled,
            "capital_ships": conditions.capital_ships,
            "capital_ships_enabled": conditions.capital_ships_enabled,
            "conditions_needed": conditions.conditions_needed,
            "min_turns": conditions.min_turns,
        }

    def dict_to_victory(self, data: Dict[str, Any]) -> VictoryConditions:
        """Convert a dictionary to victory conditions (old saves get the
        pre-M8 rule: own 60% of the planets)."""
        defaults = VictoryConditions()
        if not data:
            return defaults
        return VictoryConditions(
            planet_fraction=data.get("planet_fraction", defaults.planet_fraction),
            planet_fraction_enabled=data.get(
                "planet_fraction_enabled", defaults.planet_fraction_enabled
            ),
            tech_level=data.get("tech_level", defaults.tech_level),
            tech_fields=data.get("tech_fields", defaults.tech_fields),
            tech_enabled=data.get("tech_enabled", defaults.tech_enabled),
            score=data.get("score", defaults.score),
            score_enabled=data.get("score_enabled", defaults.score_enabled),
            exceed_second_fraction=data.get(
                "exceed_second_fraction", defaults.exceed_second_fraction
            ),
            exceed_second_enabled=data.get(
                "exceed_second_enabled", defaults.exceed_second_enabled
            ),
            capital_ships=data.get("capital_ships", defaults.capital_ships),
            capital_ships_enabled=data.get(
                "capital_ships_enabled", defaults.capital_ships_enabled
            ),
            conditions_needed=data.get(
                "conditions_needed", defaults.conditions_needed
            ),
            min_turns=data.get("min_turns", defaults.min_turns),
        )

    def score_snapshot_to_dict(self, snapshot: ScoreSnapshot) -> Dict[str, Any]:
        """Convert one turn's score row to a dictionary."""
        return {
            "turn": snapshot.turn,
            "entries": [
                {
                    "player_id": e.player_id,
                    "score": e.score,
                    "planets": e.planets,
                    "population": e.population,
                    "resources": e.resources,
                    "tech_levels": e.tech_levels,
                    "starbases": e.starbases,
                    "capital_ships": e.capital_ships,
                }
                for e in snapshot.entries
            ],
        }

    def dict_to_score_snapshot(self, data: Dict[str, Any]) -> ScoreSnapshot:
        """Convert a dictionary to one turn's score row."""
        return ScoreSnapshot(
            turn=data["turn"],
            entries=[
                ScoreEntry(
                    player_id=e["player_id"],
                    score=e.get("score", 0),
                    planets=e.get("planets", 0),
                    population=e.get("population", 0),
                    resources=e.get("resources", 0),
                    tech_levels=e.get("tech_levels", 0),
                    starbases=e.get("starbases", 0),
                    capital_ships=e.get("capital_ships", 0),
                )
                for e in data.get("entries", [])
            ],
        )

    # --- Game State ---

    def game_to_dict(self, game: GameState) -> Dict[str, Any]:
        """Convert full game state to a dictionary."""
        return {
            "schema_version": SAVE_SCHEMA_VERSION,
            "turn": game.turn,
            "galaxy": self.galaxy_to_dict(game.galaxy),
            "players": [self.player_to_dict(p) for p in game.players],
            "fleets": [self.fleet_to_dict(f) for f in game.fleets],
            "ship_designs": {
                str(k): self.design_to_dict(v)
                for k, v in game.ship_designs.items()
            },
            "minefields": [self.minefield_to_dict(m) for m in game.minefields],
            "packets": [self.packet_to_dict(p) for p in game.packets],
            "wormholes": [self.wormhole_to_dict(w) for w in game.wormholes],
            "trader": (
                self.trader_to_dict(game.trader) if game.trader else None
            ),
            "victory_conditions": self.victory_to_dict(game.victory_conditions),
            "score_history": [
                self.score_snapshot_to_dict(s) for s in game.score_history
            ],
            "next_fleet_id": game.next_fleet_id,
            "next_ship_id": game.next_ship_id,
            "next_design_id": game.next_design_id,
            "next_minefield_id": game.next_minefield_id,
            "next_packet_id": game.next_packet_id,
            "next_wormhole_id": game.next_wormhole_id,
            "seed": game.seed,
            "rng_state": self._rng_state_to_json(game.rng),
            "status": game.status,
            "winner_id": game.winner_id,
            "events": [self.event_to_dict(e) for e in game.events],
            "battles": [self.battle_to_dict(b) for b in game.battles],
        }

    def dict_to_game(self, data: Dict[str, Any]) -> GameState:
        """Convert a dictionary to game state."""
        game = GameState(
            turn=data["turn"],
            galaxy=self.dict_to_galaxy(data["galaxy"]),
            players=[self.dict_to_player(p) for p in data["players"]],
            fleets=[self.dict_to_fleet(f) for f in data["fleets"]],
            ship_designs={
                int(k): self.dict_to_design(v)
                for k, v in data.get("ship_designs", {}).items()
            },
            minefields=[
                self.dict_to_minefield(m) for m in data.get("minefields", [])
            ],
            packets=[self.dict_to_packet(p) for p in data.get("packets", [])],
            wormholes=[
                self.dict_to_wormhole(w) for w in data.get("wormholes", [])
            ],
            trader=(
                self.dict_to_trader(data["trader"])
                if data.get("trader")
                else None
            ),
            victory_conditions=self.dict_to_victory(
                data.get("victory_conditions", {})
            ),
            score_history=[
                self.dict_to_score_snapshot(s)
                for s in data.get("score_history", [])
            ],
            next_packet_id=data.get(
                "next_packet_id",
                max((p["id"] for p in data.get("packets", [])), default=0) + 1,
            ),
            next_wormhole_id=data.get(
                "next_wormhole_id",
                max((w["id"] for w in data.get("wormholes", [])), default=0) + 1,
            ),
            next_fleet_id=data.get("next_fleet_id", 1),
            next_ship_id=data.get("next_ship_id", 1),
            next_design_id=data.get(
                "next_design_id",
                max((int(k) for k in data.get("ship_designs", {})), default=0) + 1,
            ),
            next_minefield_id=data.get(
                "next_minefield_id",
                max(
                    (m["id"] for m in data.get("minefields", [])), default=0
                )
                + 1,
            ),
            seed=data.get("seed", 0),
            status=data.get("status", "active"),
            winner_id=data.get("winner_id"),
            events=[self.dict_to_event(e) for e in data.get("events", [])],
            battles=[self.dict_to_battle(b) for b in data.get("battles", [])],
        )
        rng_state = data.get("rng_state")
        if rng_state is not None:
            game.rng.setstate(self._json_to_rng_state(rng_state))
        return game

    @staticmethod
    def _rng_state_to_json(rng: _random.Random) -> List[Any]:
        version, internal, gauss_next = rng.getstate()
        return [version, list(internal), gauss_next]

    @staticmethod
    def _json_to_rng_state(state: List[Any]) -> Any:
        version, internal, gauss_next = state
        return (version, tuple(internal), gauss_next)

    # --- Events ---

    def event_to_dict(self, event: GameEvent) -> Dict[str, Any]:
        """Convert a game event to a dictionary."""
        return {
            "turn": event.turn,
            "kind": event.kind,
            "text": event.text,
            "player_id": event.player_id,
            "x": event.x,
            "y": event.y,
        }

    def dict_to_event(self, data: Dict[str, Any]) -> GameEvent:
        """Convert a dictionary to a game event."""
        return GameEvent(
            turn=data["turn"],
            kind=data["kind"],
            text=data["text"],
            player_id=data.get("player_id"),
            x=data.get("x"),
            y=data.get("y"),
        )

    # --- Orders ---

    def order_to_dict(self, order: Order) -> Dict[str, Any]:
        """Convert an order to a dictionary."""
        if isinstance(order, MoveOrder):
            return {
                "type": "move",
                "fleet_id": order.fleet_id,
                "waypoints": [self._waypoint_to_dict(w) for w in order.waypoints],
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
        elif isinstance(order, ColonizeOrder):
            return {
                "type": "colonize",
                "fleet_id": order.fleet_id,
                "planet_id": order.planet_id,
            }
        elif isinstance(order, TransferCargoOrder):
            return {
                "type": "transfer",
                "fleet_id": order.fleet_id,
                "planet_id": order.planet_id,
                "ironium": order.ironium,
                "boranium": order.boranium,
                "germanium": order.germanium,
                "colonists": order.colonists,
            }
        elif isinstance(order, TransferBetweenFleetsOrder):
            return {
                "type": "fleet_transfer",
                "fleet_id": order.fleet_id,
                "target_fleet_id": order.target_fleet_id,
                "ironium": order.ironium,
                "boranium": order.boranium,
                "germanium": order.germanium,
                "colonists": order.colonists,
                "fuel": order.fuel,
            }
        elif isinstance(order, LayMinesOrder):
            return {
                "type": "lay_mines",
                "fleet_id": order.fleet_id,
                "active": order.active,
            }
        elif isinstance(order, RemoteMineOrder):
            return {
                "type": "remote_mine",
                "fleet_id": order.fleet_id,
                "active": order.active,
            }
        elif isinstance(order, SendPacketOrder):
            return {
                "type": "send_packet",
                "planet_id": order.planet_id,
                "target_planet_id": order.target_planet_id,
                "ironium": order.ironium,
                "boranium": order.boranium,
                "germanium": order.germanium,
            }
        elif isinstance(order, ScrapFleetOrder):
            return {
                "type": "scrap",
                "fleet_id": order.fleet_id,
                "planet_id": order.planet_id,
            }
        elif isinstance(order, DetonateMinefieldsOrder):
            return {"type": "detonate_minefields"}
        elif isinstance(order, GateJumpOrder):
            return {
                "type": "gate_jump",
                "fleet_id": order.fleet_id,
                "target_planet_id": order.target_planet_id,
            }
        elif isinstance(order, InvadeOrder):
            return {
                "type": "invade",
                "fleet_id": order.fleet_id,
                "planet_id": order.planet_id,
                "colonists": order.colonists,
            }
        elif isinstance(order, SetBattlePlanOrder):
            return {
                "type": "battle_plan",
                "fleet_id": order.fleet_id,
                "tactic": order.tactic,
                "primary_target": order.primary_target,
            }
        elif isinstance(order, SetRelationOrder):
            return {
                "type": "relation",
                "player_id": order.player_id,
                "stance": order.stance,
            }
        elif isinstance(order, SetProductionOrder):
            return {
                "type": "production",
                "planet_id": order.planet_id,
                "items": [self.production_item_to_dict(i) for i in order.items],
            }
        elif isinstance(order, SetResearchOrder):
            return {
                "type": "research",
                "field": order.field,
                "budget_pct": order.budget_pct,
            }
        elif isinstance(order, CreateDesignOrder):
            return {
                "type": "create_design",
                "name": order.name,
                "hull_id": order.hull_id,
                "slot_fills": list(order.slot_fills),
            }
        elif isinstance(order, DeleteDesignOrder):
            return {
                "type": "delete_design",
                "design_id": order.design_id,
            }
        else:
            raise ValueError(f"Unknown order type: {type(order)}")

    def dict_to_order(self, data: Dict[str, Any]) -> Order:
        """Convert a dictionary to an order."""
        order_type = data["type"]
        if order_type == "move":
            return MoveOrder(
                fleet_id=data["fleet_id"],
                waypoints=self._waypoints_from_dict(data),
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
        elif order_type == "colonize":
            return ColonizeOrder(
                fleet_id=data["fleet_id"],
                planet_id=data["planet_id"],
            )
        elif order_type == "transfer":
            return TransferCargoOrder(
                fleet_id=data["fleet_id"],
                planet_id=data["planet_id"],
                ironium=data.get("ironium", 0),
                boranium=data.get("boranium", 0),
                germanium=data.get("germanium", 0),
                colonists=data.get("colonists", 0),
            )
        elif order_type == "fleet_transfer":
            return TransferBetweenFleetsOrder(
                fleet_id=data["fleet_id"],
                target_fleet_id=data["target_fleet_id"],
                ironium=data.get("ironium", 0),
                boranium=data.get("boranium", 0),
                germanium=data.get("germanium", 0),
                colonists=data.get("colonists", 0),
                fuel=data.get("fuel", 0),
            )
        elif order_type == "lay_mines":
            return LayMinesOrder(
                fleet_id=data["fleet_id"],
                active=data.get("active", True),
            )
        elif order_type == "remote_mine":
            return RemoteMineOrder(
                fleet_id=data["fleet_id"],
                active=data.get("active", True),
            )
        elif order_type == "send_packet":
            return SendPacketOrder(
                planet_id=data["planet_id"],
                target_planet_id=data["target_planet_id"],
                ironium=data.get("ironium", 0),
                boranium=data.get("boranium", 0),
                germanium=data.get("germanium", 0),
            )
        elif order_type == "scrap":
            return ScrapFleetOrder(
                fleet_id=data["fleet_id"],
                planet_id=data["planet_id"],
            )
        elif order_type == "detonate_minefields":
            return DetonateMinefieldsOrder()
        elif order_type == "gate_jump":
            return GateJumpOrder(
                fleet_id=data["fleet_id"],
                target_planet_id=data["target_planet_id"],
            )
        elif order_type == "invade":
            return InvadeOrder(
                fleet_id=data["fleet_id"],
                planet_id=data["planet_id"],
                colonists=data.get("colonists", 0),
            )
        elif order_type == "battle_plan":
            return SetBattlePlanOrder(
                fleet_id=data["fleet_id"],
                tactic=data.get("tactic", "attack"),
                primary_target=data.get("primary_target", "armed"),
            )
        elif order_type == "relation":
            return SetRelationOrder(
                player_id=data["player_id"],
                stance=data.get("stance", "enemy"),
            )
        elif order_type == "production":
            return SetProductionOrder(
                planet_id=data["planet_id"],
                items=[self.dict_to_production_item(i) for i in data.get("items", [])],
            )
        elif order_type == "research":
            return SetResearchOrder(
                field=data["field"],
                budget_pct=data.get("budget_pct", 15),
            )
        elif order_type == "create_design":
            return CreateDesignOrder(
                name=data.get("name", ""),
                hull_id=data["hull_id"],
                slot_fills=list(data.get("slot_fills", [])),
            )
        elif order_type == "delete_design":
            return DeleteDesignOrder(design_id=data["design_id"])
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
        events: Optional[List[GameEvent]] = None,
    ) -> Dict[str, Any]:
        """Generate a player's fog-of-war-filtered view of the game.

        This document is THE contract consumed by every client (web, CLI,
        AI bots). Planet dicts are augmented with `hab`, the viewing player's
        habitability rating for that planet.
        """
        from ..engine.economy import mining_rates, planet_resources
        from ..engine.habitability import habitability
        from ..engine import rules
        from ..engine.minefields import mine_rules, minefield_radius
        from ..engine.planetary import defense_coverage
        from ..engine.research import cost_for_level, field_cost_multiplier

        player = game.get_player(player_id)

        my_planets = [p for p in scan_result.visible_planets if p.owner_id == player_id]
        my_fleets = [f for f in scan_result.visible_fleets if f.owner_id == player_id]
        scanned_planets = [
            p for p in scan_result.visible_planets if p.owner_id != player_id
        ]
        scanned_fleets = [
            f for f in scan_result.visible_fleets if f.owner_id != player_id
        ]

        def planet_view(planet: Planet, detail: str = "full") -> Dict[str, Any]:
            """One planet at one of three intel levels (M7).

            ``full``    — own planets, and scanned planets a penetrating
                          scanner reaches: everything.
            ``surface`` — scanned normally: who owns it, how many live
                          there, whether a starbase guards it; the
                          internals (installations, stockpiles, build
                          queue) stay secret without a penetrating scan.
            ``survey``  — remembered but out of range: static survey only.
            """
            d = self.planet_to_dict(planet)
            d["hab"] = habitability(player.race, planet) if player else 0
            owner = game.get_player(planet.owner_id) if planet.owner_id else None
            owner_race = owner.race if owner else None
            d["resources_per_turn"] = planet_resources(planet, owner_race)
            d["mining_per_turn"] = mining_rates(planet, owner_race)
            # Defense coverage is shown only for the viewer's own planets
            # (it would leak the owner's energy tech otherwise)
            d["defense_coverage"] = (
                round(defense_coverage(player, planet.defenses), 4)
                if planet.owner_id == player_id
                else 0.0
            )
            d["detail"] = detail
            if detail in ("surface", "survey"):
                # Installations and logistics need a penetrating scanner
                d["mines"] = 0
                d["factories"] = 0
                d["defenses"] = 0
                d["surface_ironium"] = 0
                d["surface_boranium"] = 0
                d["surface_germanium"] = 0
                d["production_queue"] = []
                d["resources_per_turn"] = 0
                d["mining_per_turn"] = {"ironium": 0, "boranium": 0, "germanium": 0}
            if detail == "survey":
                # Out-of-scanner-range planets show only static survey data
                d["owner_id"] = None
                d["population"] = 0
                d["has_stargate"] = False
                d["starbase"] = None
            return d

        def design_view(design: ShipDesign) -> Optional[Dict[str, Any]]:
            """A design as this player may see it, or None if invisible.

            Own and shared designs are fully visible. Enemy designs appear
            once one of their ships is scanned — name and hull type only —
            and reveal full stats only after meeting them in battle
            (the battle-scan rule).
            """
            mine = design.owner_id is None or design.owner_id == player_id
            if mine:
                d = self.design_to_dict(design)
                d["available"] = shipyard.can_build(player, design) if player else False
                return d
            known = player is not None and design.id in player.known_enemy_designs
            scanned = design.id in scanned_design_ids
            if not known and not scanned:
                return None
            if known:
                d = self.design_to_dict(design)
            else:
                # Battle-scan rule: until met in combat, only name + hull
                d = self.design_to_dict(
                    ShipDesign(
                        id=design.id,
                        name=design.name,
                        owner_id=design.owner_id,
                        hull_id=design.hull_id,
                        fuel_capacity=0,
                        scanner_range=0.0,
                        warp_efficiency=0.0,
                        armor=0,
                        cost_resources=0,
                    )
                )
            d["available"] = False
            return d

        scanned_design_ids = {s.design_id for f in scanned_fleets for s in f.ships}
        # Scanned enemy planets reveal their starbase's design (name + hull,
        # same battle-scan rule as fleets)
        scanned_design_ids |= {
            p.starbase.design_id
            for p in scanned_planets
            if p.starbase is not None
        }

        def enemy_fleet_view(fleet: Fleet) -> Dict[str, Any]:
            """A scanned enemy fleet: current heading shown, route and
            battle plan hidden."""
            d = self.fleet_to_dict(fleet)
            d["waypoints"] = []
            d["battle_plan"] = None
            return d

        result = {
            "player_id": player_id,
            "turn": game.turn,
            "game_status": game.status,
            "winner_id": game.winner_id,
            "galaxy": {"width": game.galaxy.width, "height": game.galaxy.height},
            # Public roster + this player's resolved stance toward everyone
            # else (missing relation entries resolve to the "enemy" default)
            "players": [
                {"id": p.id, "name": p.name, "eliminated": p.eliminated}
                for p in game.players
            ],
            "relations": (
                {
                    str(p.id): player.relation_to(p.id)
                    for p in game.players
                    if p.id != player_id
                }
                if player
                else {}
            ),
            "race": self.race_to_dict(player.race) if player else None,
            "home_world_id": player.home_world_id if player else None,
            "tech_levels": dict(player.tech_levels) if player else {},
            "research_field": player.research_field if player else "",
            "research_budget_pct": player.research_budget_pct if player else 0,
            "research_progress": dict(player.research_progress) if player else {},
            # Cost of the NEXT level in each field, so clients never have to
            # duplicate the engine's cost formula
            "research_next_cost": (
                {
                    field: cost_for_level(level, field_cost_multiplier(player, field))
                    for field, level in player.tech_levels.items()
                }
                if player
                else {}
            ),
            # Resources this player will divert to research next turn at the
            # current budget (same skim the economy phase applies)
            "research_per_turn": (
                sum(
                    planet_resources(p, player.race)
                    * player.research_budget_pct
                    // 100
                    for p in game.galaxy.planets
                    if p.owner_id == player_id and p.population > 0
                )
                if player
                else 0
            ),
            "ship_designs": [
                view
                for design in game.ship_designs.values()
                for view in [design_view(design)]
                if view is not None
            ],
            # Designer catalogs (availability = tech requirements met)
            "hulls": [
                {
                    **self.hull_to_dict(hull),
                    "available": shipyard.meets_tech(player, hull.tech_requirements)
                    if player
                    else False,
                }
                for hull in shipyard.HULLS.values()
            ],
            "components": [
                {
                    **self.component_to_dict(comp),
                    "available": shipyard.meets_tech(player, comp.tech_requirements)
                    if player
                    else False,
                }
                for comp in shipyard.COMPONENTS.values()
            ],
            "my_planets": [planet_view(p) for p in my_planets],
            "my_fleets": [self.fleet_to_dict(f) for f in my_fleets],
            # Scanned worlds read at "surface" detail unless a penetrating
            # scanner is close enough to see inside them
            "scanned_planets": [
                planet_view(
                    p,
                    detail=(
                        "full"
                        if p.id in scan_result.penetrating_planet_ids
                        else "surface"
                    ),
                )
                for p in scanned_planets
            ],
            # Enemy fleets reveal their current heading but not their full
            # planned route (the waypoint list is redacted).
            "scanned_fleets": [enemy_fleet_view(f) for f in scanned_fleets],
            # Previously explored planets currently out of scanner range
            # (static survey data only)
            "known_planets": [
                planet_view(p, detail="survey")
                for p in game.galaxy.planets
                if player
                and p.id in player.known_planets
                and p.id not in {vp.id for vp in scan_result.visible_planets}
            ],
            # Detected minefields (own + any enemy field a scanner reaches)
            "minefields": [
                {
                    **self.minefield_to_dict(m),
                    "radius": minefield_radius(m.num_mines, m.kind),
                    # Clients need the per-kind safe warp to route around
                    # fields without duplicating the rules table
                    "safe_warp": mine_rules(m.kind)["safe_warp"],
                }
                for m in scan_result.visible_minefields
            ],
            # Mineral packets: own ones always, others once a scanner
            # reaches them (they are big, hot and hard to miss)
            "packets": [
                self.packet_to_dict(p)
                for p in game.packets
                if p.owner_id == player_id
                or any(
                    p.distance_to(f.x, f.y)
                    <= f.get_scanner_range(game.ship_designs)
                    for f in my_fleets
                )
                or any(
                    p.distance_to(pl.x, pl.y) <= rules.PLANET_SCANNER_RANGE
                    for pl in my_planets
                )
            ],
            # Wormhole mouths the player has a scanner on
            "wormholes": [
                self.wormhole_to_dict(w)
                for w in game.wormholes
                if any(
                    w.distance_to(f.x, f.y)
                    <= f.get_scanner_range(game.ship_designs)
                    for f in my_fleets
                )
                or any(
                    w.distance_to(pl.x, pl.y) <= rules.PLANET_SCANNER_RANGE
                    for pl in my_planets
                )
            ],
            # The Mystery Trader, once someone can see it
            "trader": (
                self.trader_to_dict(game.trader)
                if game.trader is not None
                and (
                    any(
                        game.trader.distance_to(f.x, f.y)
                        <= f.get_scanner_range(game.ship_designs)
                        for f in my_fleets
                    )
                    or any(
                        game.trader.distance_to(pl.x, pl.y)
                        <= rules.PLANET_SCANNER_RANGE
                        for pl in my_planets
                    )
                )
                else None
            ),
            # The game's win conditions and the public score graph — both
            # deliberately open information for every player
            "victory_conditions": self.victory_to_dict(game.victory_conditions),
            "score_history": [
                self.score_snapshot_to_dict(s) for s in game.score_history
            ],
            # Full structured logs of this turn's battles the player fought
            # in (participation = owning a token; battle-scan already
            # reveals the designs involved)
            "battles": [
                self.battle_to_dict(b)
                for b in game.battles
                if any(t.owner_id == player_id for t in b.tokens)
            ],
            "events": [self.event_to_dict(e) for e in (events or [])],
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
