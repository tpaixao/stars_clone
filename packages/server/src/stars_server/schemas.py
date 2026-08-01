"""Pydantic models for the HTTP API.

These mirror the engine Serializer's dict shapes exactly — a contract test
asserts serializer output validates against them, so drift fails CI. The
engine itself stays pure dataclasses; Pydantic lives only at this boundary.
"""

from __future__ import annotations

from typing import Annotated, Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

# --- shared view fragments ---


class ProductionItemModel(BaseModel):
    item_type: Literal[
        "mine",
        "factory",
        "defense",
        "ship",
        "stargate",
        "starbase",
        "mass_driver",
        "terraform_gravity",
        "terraform_temperature",
        "terraform_radiation",
    ]
    quantity: int = 1
    design_id: Optional[int] = None
    progress: int = 0
    minerals_paid: bool = False


class ShipView(BaseModel):
    id: int
    design_id: int
    fuel: int
    cargo_ironium: int = 0
    cargo_boranium: int = 0
    cargo_germanium: int = 0
    cargo_colonists: int = 0
    damage: int = 0


class PlanetView(BaseModel):
    id: int
    name: str
    x: float
    y: float
    gravity: int
    temperature: int
    radiation: int
    ironium: int
    boranium: int
    germanium: int
    owner_id: Optional[int] = None
    population: int = 0
    mines: int = 0
    factories: int = 0
    defenses: int = 0
    has_stargate: bool = False
    has_mass_driver: bool = False
    surface_ironium: int = 0
    surface_boranium: int = 0
    surface_germanium: int = 0
    mined_ironium_total: int = 0
    mined_boranium_total: int = 0
    mined_germanium_total: int = 0
    starbase: Optional[ShipView] = None
    production_queue: List[ProductionItemModel] = []
    original_gravity: Optional[int] = None
    original_temperature: Optional[int] = None
    original_radiation: Optional[int] = None
    hab: int = 0
    resources_per_turn: int = 0
    mining_per_turn: Dict[str, int] = {}
    # Fraction of incoming bombs/troops the defenses stop (own planets only)
    defense_coverage: float = 0.0
    # Intel level: "full" (own, or a penetrating scanner is in range),
    # "surface" (scanned normally — owner/population only), or "survey"
    # (remembered, out of range — static environment data only)
    detail: Literal["full", "surface", "survey"] = "full"


class WaypointTask(BaseModel):
    kind: Literal["colonize", "transfer", "invade", "remote_mine"]
    planet_id: int = 0
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0


class Waypoint(BaseModel):
    x: float
    y: float
    warp_speed: int = 6
    task: Optional[WaypointTask] = None


BattleTactic = Literal["attack", "disengage"]
TargetPriority = Literal["any", "armed", "unarmed", "starbase"]
RelationStance = Literal["friend", "neutral", "enemy"]


class BattlePlanModel(BaseModel):
    tactic: BattleTactic = "attack"
    primary_target: TargetPriority = "armed"


class FleetView(BaseModel):
    id: int
    name: str
    owner_id: int
    x: float
    y: float
    ships: List[ShipView]
    waypoints: List[Waypoint] = []
    laying_mines: bool = False
    remote_mining: bool = False
    # Redacted (None) on scanned enemy fleets.
    battle_plan: Optional[BattlePlanModel] = None
    # First-leg scalars, kept for clients that track a single destination.
    destination_x: Optional[float] = None
    destination_y: Optional[float] = None
    warp_speed: int = 0


MineKind = Literal["standard", "heavy", "speed_trap"]


class MinefieldView(BaseModel):
    id: int
    owner_id: int
    x: float
    y: float
    num_mines: int
    kind: MineKind = "standard"
    radius: float
    # Highest warp that crosses this field kind safely
    safe_warp: int = 4


class RaceView(BaseModel):
    """A race document (also accepted as input at game create/join)."""

    name: str
    scanner_bonus: float = 0.0
    ideal_gravity: int = 50
    gravity_low: int = 0
    gravity_high: int = 100
    ideal_temperature: int = 50
    temperature_low: int = 0
    temperature_high: int = 100
    ideal_radiation: int = 50
    radiation_low: int = 0
    radiation_high: int = 100
    immunities: List[str] = []
    growth_rate: float = 0.10
    colonists_per_resource: int = 1000
    colonists_per_factory: int = 2500
    factory_output: int = 1
    colonists_per_mine: int = 1000
    mine_output: float = 1.0
    research_cost_multipliers: Dict[str, float] = {}
    prt: str = "JOAT"
    lrts: List[str] = []


class WeaponBatteryView(BaseModel):
    """One (kind, range) weapon class of a compiled design."""

    kind: Literal["beam", "torpedo"]
    range: int
    attack: int
    accuracy: float = 0.0


class DesignStats(BaseModel):
    """Compiled aggregate stats of a ship design (serializer design dict)."""

    id: int
    name: str
    owner_id: Optional[int] = None
    hull_id: Optional[int] = None
    slot_fills: List[Optional[int]] = []
    fuel_capacity: int
    scanner_range: float
    warp_efficiency: float
    mass: int = 0
    fuel_usage: List[int] = []
    beam_attack: int = 0
    torpedo_attack: int = 0
    torpedo_accuracy: float = 0.0
    computer_bonus: float = 0.0
    jammer_penalty: float = 0.0
    penetrating_range: float = 0.0
    cloak: float = 0.0
    tachyon: float = 0.0
    initiative: int = 0
    weapons: List[WeaponBatteryView] = []
    bomb_kill_pct: float = 0.0
    bomb_smart_pct: float = 0.0
    bomb_min_kill: int = 0
    bomb_installations: int = 0
    armor: int = 0
    shields: int = 0
    cargo_capacity: int
    is_colonizer: bool
    mine_laying: int = 0
    mine_type: MineKind = "standard"
    mining_rate: int = 0
    cost_resources: int
    cost_ironium: int
    cost_boranium: int
    cost_germanium: int
    tech_requirements: Dict[str, int]


class DesignView(DesignStats):
    available: bool


SlotType = Literal[
    "engine", "weapon", "defense", "electronics", "mechanical", "bomb", "general"
]


class HullView(BaseModel):
    id: int
    name: str
    base_armor: int
    base_fuel: int
    base_scanner: float
    mass: int = 0
    slots: List[SlotType]
    cost_resources: int
    cost_ironium: int
    cost_boranium: int
    cost_germanium: int
    tech_requirements: Dict[str, int]
    requires_colonization_module: bool
    is_starbase: bool = False
    dock_capacity: int = 0
    initiative: int = 0
    available: bool


class ComponentView(BaseModel):
    id: int
    name: str
    slot: SlotType
    cost_resources: int
    cost_ironium: int
    cost_boranium: int
    cost_germanium: int
    tech_requirements: Dict[str, int]
    mass: int = 0
    warp_efficiency: float = 0.0
    fuel_bonus: int = 0
    fuel_usage: List[int] = []
    kind: Literal["", "beam", "torpedo"] = ""
    attack: int = 0
    accuracy: float = 0.0
    range: int = 0
    initiative: int = 0
    armor: int = 0
    shield: int = 0
    scanner_range: float = 0.0
    computer_bonus: float = 0.0
    jammer_penalty: float = 0.0
    penetrating_range: float = 0.0
    cloak: float = 0.0
    tachyon: float = 0.0
    cargo: int = 0
    is_colonizer: bool = False
    mine_laying: int = 0
    mine_type: str = ""
    mining_rate: int = 0
    bomb_kill_pct: float = 0.0
    bomb_min_kill: int = 0
    bomb_installations: int = 0
    bomb_smart: bool = False
    available: bool


class PacketView(BaseModel):
    """A mineral packet in flight."""

    id: int
    owner_id: int
    x: float
    y: float
    target_planet_id: int
    warp: int
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0


class WormholeView(BaseModel):
    """One mouth of a wormhole pair."""

    id: int
    partner_id: int
    x: float
    y: float
    stability: Literal["stable", "unstable"] = "stable"


class TraderView(BaseModel):
    """The Mystery Trader's position and heading."""

    x: float
    y: float
    destination_x: float
    destination_y: float


class VictoryConditionsView(BaseModel):
    """The win conditions a game plays by (public to every player)."""

    planet_fraction: float = 0.60
    planet_fraction_enabled: bool = True
    tech_level: int = 22
    tech_fields: int = 4
    tech_enabled: bool = False
    score: int = 11_000
    score_enabled: bool = False
    exceed_second_fraction: float = 0.20
    exceed_second_enabled: bool = False
    capital_ships: int = 100
    capital_ships_enabled: bool = False
    conditions_needed: int = 1
    min_turns: int = 30


class ScoreEntryView(BaseModel):
    player_id: int
    score: int = 0
    planets: int = 0
    population: int = 0
    resources: int = 0
    tech_levels: int = 0
    starbases: int = 0
    capital_ships: int = 0


class ScoreSnapshotView(BaseModel):
    """One turn of the public score graph."""

    turn: int
    entries: List[ScoreEntryView] = []


class BattleTokenView(BaseModel):
    """One design-token of a battle (see the engine's BattleTokenRecord)."""

    token_id: int
    owner_id: int
    fleet_id: int
    fleet_name: str
    design_id: int
    design_name: str
    initiative: int = 0
    is_starbase: bool = False
    count_start: int = 0
    count_end: int = 0
    fled: bool = False


class BattleActionView(BaseModel):
    kind: Literal["fire", "flee"]
    token_id: int
    target_id: Optional[int] = None
    weapon: Literal["", "beam", "torpedo"] = ""
    range: int = 0
    accuracy: float = 0.0
    damage_shields: int = 0
    damage_armor: int = 0
    ships_destroyed: int = 0


class BattleRoundView(BaseModel):
    round: int
    range: int
    actions: List[BattleActionView] = []


class BattleView(BaseModel):
    """Structured per-round battle log (rich enough for a battle VCR)."""

    id: int
    turn: int
    x: float
    y: float
    planet_id: Optional[int] = None
    tokens: List[BattleTokenView] = []
    rounds: List[BattleRoundView] = []


class PlayerPublicView(BaseModel):
    """The public roster entry every player sees for every player."""

    id: int
    name: str
    eliminated: bool = False


class EventView(BaseModel):
    turn: int
    kind: str
    text: str
    player_id: Optional[int] = None
    x: Optional[float] = None
    y: Optional[float] = None


class GalaxyDims(BaseModel):
    width: float
    height: float


class OrderResultView(BaseModel):
    success: bool
    message: str
    order: Dict[str, Any]


# --- orders (requests) ---


class MoveOrderIn(BaseModel):
    type: Literal["move"]
    fleet_id: int
    waypoints: List[Waypoint] = []
    # Legacy single-destination form (still emitted by the bot); the engine
    # builds a one-waypoint route from these when waypoints is empty.
    destination_x: Optional[float] = None
    destination_y: Optional[float] = None
    warp_speed: Optional[int] = None


class SplitOrderIn(BaseModel):
    type: Literal["split"]
    fleet_id: int
    ship_ids: List[int]
    new_fleet_name: str = ""


class MergeOrderIn(BaseModel):
    type: Literal["merge"]
    fleet_ids: List[int]
    target_fleet_id: int


class ColonizeOrderIn(BaseModel):
    type: Literal["colonize"]
    fleet_id: int
    planet_id: int


class TransferOrderIn(BaseModel):
    type: Literal["transfer"]
    fleet_id: int
    planet_id: int
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0


class FleetTransferOrderIn(BaseModel):
    """Fuel/cargo between co-located own fleets; positive = give to target."""

    type: Literal["fleet_transfer"]
    fleet_id: int
    target_fleet_id: int
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0
    fuel: int = 0


class LayMinesOrderIn(BaseModel):
    type: Literal["lay_mines"]
    fleet_id: int
    active: bool = True


class SendPacketOrderIn(BaseModel):
    """Hurl surface minerals from a mass-driver planet at another planet."""

    type: Literal["send_packet"]
    planet_id: int
    target_planet_id: int
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0


class RemoteMineOrderIn(BaseModel):
    """Toggle robot mining of the uninhabited planet the fleet orbits."""

    type: Literal["remote_mine"]
    fleet_id: int
    active: bool = True


class ScrapOrderIn(BaseModel):
    """Scrap a fleet at an owned planet, recovering minerals."""

    type: Literal["scrap"]
    fleet_id: int
    planet_id: int


class DetonateMinefieldsOrderIn(BaseModel):
    """Blow this player's own standard minefields (Space Demolition only)."""

    type: Literal["detonate_minefields"]


class GateJumpOrderIn(BaseModel):
    type: Literal["gate_jump"]
    fleet_id: int
    target_planet_id: int


class InvadeOrderIn(BaseModel):
    """Drop colonists from a co-located fleet onto an enemy planet."""

    type: Literal["invade"]
    fleet_id: int
    planet_id: int
    colonists: int


class BattlePlanOrderIn(BaseModel):
    """Set a fleet's battle plan (persists on the fleet until changed)."""

    type: Literal["battle_plan"]
    fleet_id: int
    tactic: BattleTactic = "attack"
    primary_target: TargetPriority = "armed"


class RelationOrderIn(BaseModel):
    """Set this player's stance toward another player."""

    type: Literal["relation"]
    player_id: int
    stance: RelationStance = "enemy"


class ProductionOrderIn(BaseModel):
    type: Literal["production"]
    planet_id: int
    items: List[ProductionItemModel]


class ResearchOrderIn(BaseModel):
    type: Literal["research"]
    field: Literal[
        "energy",
        "weapons",
        "propulsion",
        "construction",
        "electronics",
        "biotechnology",
    ]
    budget_pct: int = Field(default=15, ge=0, le=100)


class CreateDesignOrderIn(BaseModel):
    type: Literal["create_design"]
    name: str
    hull_id: int
    slot_fills: List[Optional[int]] = []


class DeleteDesignOrderIn(BaseModel):
    type: Literal["delete_design"]
    design_id: int


OrderIn = Annotated[
    Union[
        MoveOrderIn,
        SplitOrderIn,
        MergeOrderIn,
        ColonizeOrderIn,
        TransferOrderIn,
        FleetTransferOrderIn,
        LayMinesOrderIn,
        RemoteMineOrderIn,
        SendPacketOrderIn,
        ScrapOrderIn,
        DetonateMinefieldsOrderIn,
        GateJumpOrderIn,
        InvadeOrderIn,
        BattlePlanOrderIn,
        RelationOrderIn,
        ProductionOrderIn,
        ResearchOrderIn,
        CreateDesignOrderIn,
        DeleteDesignOrderIn,
    ],
    Field(discriminator="type"),
]


class OrdersDocument(BaseModel):
    """A player's complete orders for one turn (replace-whole-document)."""

    turn: int
    orders: List[OrderIn] = []


# --- top-level requests / responses ---


class PlayerSlotIn(BaseModel):
    name: str
    is_ai: bool = False
    # Custom race for this slot (None = default race; AI slots without a
    # race get a server-side preset)
    race: Optional[RaceView] = None


class CreateGameRequest(BaseModel):
    name: str
    galaxy_size: Literal["small", "medium", "large"] = "medium"
    seed: Optional[int] = None
    players: List[PlayerSlotIn]
    # Omit for the classic rule: own 60% of the planets
    victory_conditions: Optional[VictoryConditionsView] = None


class CreateGameResponse(BaseModel):
    game_id: str
    player_id: int
    token: str
    status: str


class JoinGameRequest(BaseModel):
    name: Optional[str] = None
    race: Optional[RaceView] = None


class PreviewRaceRequest(BaseModel):
    race: RaceView


class PreviewRaceResponse(BaseModel):
    valid: bool
    points_remaining: int
    point_budget: int
    errors: List[str]


class JoinGameResponse(BaseModel):
    player_id: int
    token: str
    name: str


class GameListEntry(BaseModel):
    game_id: str
    name: str
    status: str
    current_turn: int
    num_players: int
    open_slots: int


class DeleteGameResponse(BaseModel):
    deleted: bool
    game_id: str


class PlayerMeta(BaseModel):
    player_id: int
    name: str
    is_ai: bool
    submitted: bool


class GameMeta(BaseModel):
    game_id: str
    name: str
    status: str
    current_turn: int
    players: List[PlayerMeta]


class PlayerViewResponse(BaseModel):
    """A player's fog-filtered view — THE client contract."""

    player_id: int
    turn: int
    game_status: str
    winner_id: Optional[int] = None
    galaxy: GalaxyDims
    players: List[PlayerPublicView] = []
    # This player's resolved stance toward every other player (keys are
    # player ids as strings, JSON-style)
    relations: Dict[str, RelationStance] = {}
    race: Optional[RaceView] = None
    home_world_id: Optional[int] = None
    tech_levels: Dict[str, int]
    research_field: str
    research_budget_pct: int
    research_progress: Dict[str, int]
    research_next_cost: Dict[str, int] = {}
    research_per_turn: int = 0
    ship_designs: List[DesignView]
    hulls: List[HullView] = []
    components: List[ComponentView] = []
    my_planets: List[PlanetView]
    my_fleets: List[FleetView]
    scanned_planets: List[PlanetView]
    scanned_fleets: List[FleetView]
    known_planets: List[PlanetView] = []
    minefields: List[MinefieldView] = []
    packets: List[PacketView] = []
    wormholes: List[WormholeView] = []
    trader: Optional[TraderView] = None
    victory_conditions: VictoryConditionsView = VictoryConditionsView()
    score_history: List[ScoreSnapshotView] = []
    battles: List[BattleView] = []
    events: List[EventView]
    order_results: Optional[List[OrderResultView]] = None
    staged_orders: Optional[Dict[str, Any]] = None


class SubmitOrdersResponse(BaseModel):
    accepted: bool
    turn_processed: bool


class PreviewDesignRequest(BaseModel):
    """A prospective design to compile/validate against the player's tech."""

    name: str = ""
    hull_id: int
    slot_fills: List[Optional[int]] = []


class PreviewDesignResponse(BaseModel):
    valid: bool
    errors: List[str] = []
    # Compiled aggregates + cost; None when the recipe cannot be compiled
    # at all (unknown hull/component or wrong slot count)
    stats: Optional[DesignStats] = None
