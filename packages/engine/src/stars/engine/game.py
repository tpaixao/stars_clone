"""Game state management."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional, List, Dict

from ..models.battle import BattleRecord
from ..models.events import GameEvent
from ..models.galaxy import Galaxy
from ..models.fleet import Fleet, Ship, ShipDesign
from ..models.minefield import Minefield
from ..models.packet import MineralPacket
from ..models.player import Player, Race
from ..models.trader import MysteryTrader
from ..models.victory import ScoreSnapshot, VictoryConditions
from ..models.wormhole import Wormhole
from . import racewizard, rules, shipyard
from .generator import GalaxyGenerator


@dataclass
class GameState:
    """Complete game state."""

    turn: int
    galaxy: Galaxy
    players: List[Player]
    fleets: List[Fleet]
    ship_designs: Dict[int, ShipDesign] = field(default_factory=dict)
    minefields: List[Minefield] = field(default_factory=list)
    # Mineral packets in flight between planets (M8)
    packets: List[MineralPacket] = field(default_factory=list)
    # Unowned wormhole pairs scattered through the galaxy (M8)
    wormholes: List[Wormhole] = field(default_factory=list)
    # The Mystery Trader, while one is abroad (M8)
    trader: Optional[MysteryTrader] = None
    next_fleet_id: int = 1
    next_ship_id: int = 1
    next_design_id: int = 1
    next_minefield_id: int = 1
    next_packet_id: int = 1
    next_wormhole_id: int = 1
    # Seeded RNG: ALL randomness during turn processing must come from here
    # so that same seed + same orders => identical game (replay/determinism).
    seed: int = 0
    rng: Optional[random.Random] = field(default=None, repr=False, compare=False)
    # Lifecycle
    status: str = "active"  # "active" | "finished"
    winner_id: Optional[int] = None
    # Events generated during the most recent turn processing
    events: List[GameEvent] = field(default_factory=list)
    # Structured battle logs from the most recent turn processing (cleared
    # alongside events at the start of each turn)
    battles: List[BattleRecord] = field(default_factory=list)
    # Which win conditions this game plays by (defaults = the pre-M8 rule)
    victory_conditions: VictoryConditions = field(
        default_factory=VictoryConditions
    )
    # Public score graph: one row per processed turn, visible to everyone
    score_history: List[ScoreSnapshot] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.rng is None:
            self.rng = random.Random(self.seed)

    def get_player(self, player_id: int) -> Optional[Player]:
        """Get a player by ID."""
        for player in self.players:
            if player.id == player_id:
                return player
        return None

    def get_fleet(self, fleet_id: int) -> Optional[Fleet]:
        """Get a fleet by ID."""
        for fleet in self.fleets:
            if fleet.id == fleet_id:
                return fleet
        return None

    def get_player_fleets(self, player_id: int) -> List[Fleet]:
        """Get all fleets owned by a player."""
        return [f for f in self.fleets if f.owner_id == player_id]

    def get_fleets_at(self, x: float, y: float, tolerance: float = 0.1) -> List[Fleet]:
        """Get all fleets at a location."""
        return [
            f for f in self.fleets
            if abs(f.x - x) < tolerance and abs(f.y - y) < tolerance
        ]

    def add_fleet(self, fleet: Fleet) -> None:
        """Add a fleet to the game."""
        self.fleets.append(fleet)

    def remove_fleet(self, fleet_id: int) -> Optional[Fleet]:
        """Remove and return a fleet from the game."""
        for i, fleet in enumerate(self.fleets):
            if fleet.id == fleet_id:
                return self.fleets.pop(i)
        return None

    def allocate_fleet_id(self) -> int:
        """Get the next available fleet ID."""
        fid = self.next_fleet_id
        self.next_fleet_id += 1
        return fid

    def allocate_ship_id(self) -> int:
        """Get the next available ship ID."""
        sid = self.next_ship_id
        self.next_ship_id += 1
        return sid

    def allocate_design_id(self) -> int:
        """Get the next available ship design ID."""
        did = self.next_design_id
        self.next_design_id += 1
        return did

    def get_minefield(self, minefield_id: int) -> Optional[Minefield]:
        """Get a minefield by ID."""
        for minefield in self.minefields:
            if minefield.id == minefield_id:
                return minefield
        return None

    def add_minefield(self, minefield: Minefield) -> None:
        """Add a minefield to the game."""
        self.minefields.append(minefield)

    def allocate_minefield_id(self) -> int:
        """Get the next available minefield ID."""
        mid = self.next_minefield_id
        self.next_minefield_id += 1
        return mid

    def allocate_packet_id(self) -> int:
        """Get the next available mineral-packet ID."""
        pid = self.next_packet_id
        self.next_packet_id += 1
        return pid

    def allocate_wormhole_id(self) -> int:
        """Get the next available wormhole ID."""
        wid = self.next_wormhole_id
        self.next_wormhole_id += 1
        return wid


def create_new_game(
    player_names: List[str],
    galaxy_size: str = "medium",
    seed: Optional[int] = None,
    races: Optional[List[Optional[Race]]] = None,
    victory_conditions: Optional[VictoryConditions] = None,
) -> GameState:
    """Create a new game with the given players.

    Args:
        player_names: Names for each player
        galaxy_size: "small", "medium", or "large"
        seed: Random seed for reproducibility
        races: Optional custom race per player (None entries = default race).
            Callers are responsible for validating via racewizard first.
        victory_conditions: Which win conditions this game plays by
            (None = the default table: own 60% of the planets).
    """
    # Size presets
    sizes = {
        "small": (100, 100, 20),
        "medium": (200, 200, 50),
        "large": (400, 400, 100),
    }
    width, height, num_planets = sizes.get(galaxy_size, sizes["medium"])

    if seed is None:
        seed = random.randrange(2**31)
    generator = GalaxyGenerator(seed)

    # Generate galaxy
    galaxy = generator.generate_galaxy(
        width=width,
        height=height,
        num_planets=num_planets,
    )

    # Create players
    players = []
    for i, name in enumerate(player_names):
        race = races[i] if races and i < len(races) and races[i] else None
        if race is None:
            race = generator.create_default_race(f"{name}'s Race")
        player = Player(
            id=i + 1,
            name=name,
            race=race,
        )
        # Trait-derived starting tech (e.g. IFE grants propulsion 1)
        for tech_field, level in racewizard.starting_tech(race).items():
            player.tech_levels[tech_field] = max(
                player.tech_levels.get(tech_field, 0), level
            )
        players.append(player)

    # Assign homeworlds
    generator.assign_homeworlds(galaxy, players)

    # Every player starts with the shared compiled starter Scout and the
    # shared starter Space Dock design; all other designs are player-created
    # via CreateDesignOrder.
    starter = shipyard.starter_design(design_id=1)
    starter_base = shipyard.starter_starbase_design(design_id=2)
    ship_designs = {starter.id: starter, starter_base.id: starter_base}

    # Create starting fleets and homeworld starbases
    fleets = []
    fleet_id = 1
    ship_id = 1
    for player in players:
        if player.home_world_id is not None:
            hw = galaxy.get_planet(player.home_world_id)
            if hw:
                fleet = generator.generate_starting_fleet(
                    fleet_id, player, hw.x, hw.y, starter
                )
                # Update ship IDs
                for ship in fleet.ships:
                    ship.id = ship_id
                    ship_id += 1
                fleets.append(fleet)
                fleet_id += 1
                hw.starbase = Ship(id=ship_id, design_id=starter_base.id)
                ship_id += 1

    game = GameState(
        turn=1,
        galaxy=galaxy,
        players=players,
        fleets=fleets,
        ship_designs=ship_designs,
        next_fleet_id=fleet_id,
        next_ship_id=ship_id,
        next_design_id=starter_base.id + 1,
        seed=seed,
        rng=random.Random(seed),
        victory_conditions=victory_conditions or VictoryConditions(),
    )
    # Wormhole pairs are part of the map, so they come from the same seed.
    # (Imported here: wormholes.py needs GameState, which is defined above.)
    from . import wormholes

    wormholes.generate_wormholes(
        game, rules.WORMHOLE_PAIRS.get(galaxy_size, 2)
    )
    return game
