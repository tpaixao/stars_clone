"""Fleet and Ship models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, List, Dict

from .battle import BattlePlan


@dataclass(frozen=True)
class WeaponBattery:
    """A design's weapons of one (kind, range) class, aggregated.

    Combat fires batteries independently: a battery may shoot only while the
    battle range is at or below its ``range`` class.
    """

    kind: str  # "beam" | "torpedo"
    range: int
    attack: int  # total attack of this battery per ship
    accuracy: float = 0.0  # best base accuracy (torpedoes only)


@dataclass
class ShipDesign:
    """A compiled ship design: aggregate stats over a hull + slot fills.

    Designs are immutable once created. ``owner_id`` None means a shared
    starter design every player may build. ``hull_id``/``slot_fills`` record
    the recipe; all game systems read only the compiled aggregates below.
    """

    id: int
    name: str
    owner_id: Optional[int] = None  # None = shared/starter design
    hull_id: Optional[int] = None
    slot_fills: List[Optional[int]] = field(default_factory=list)  # component id per slot
    fuel_capacity: int = 100
    scanner_range: float = 50.0  # Light-years
    warp_efficiency: float = 1.0  # fuel cost multiplier (lower = better)
    mass: int = 0  # dry mass in kT (hull + components); cargo adds on top
    # Engine fuel-usage factor per warp 1..10 (index warp-1); element-wise
    # worst across the design's engines. Empty = derive from warp_efficiency.
    fuel_usage: tuple = ()
    # Combat aggregates
    beam_attack: int = 0
    torpedo_attack: int = 0
    torpedo_accuracy: float = 0.0  # best fitted torpedo's base accuracy
    computer_bonus: float = 0.0  # best fitted battle computer
    jammer_penalty: float = 0.0  # best fitted jammer
    # Intel (M7): penetrating scanning sees planet details past normal
    # range; cloak shrinks enemy scanner ranges against this ship, and
    # tachyon detectors shrink enemy cloaks back.
    penetrating_range: float = 0.0
    cloak: float = 0.0
    tachyon: float = 0.0
    # Firing order: higher-initiative tokens shoot first each round
    initiative: int = 0
    # Weapons grouped by (kind, range) class; empty on pre-M5 designs
    # (combat backfills from the beam/torpedo aggregates via batteries())
    weapons: List[WeaponBattery] = field(default_factory=list)
    armor: int = 20  # permanent hit points (damage persists)
    shields: int = 0  # absorbed first, fully regenerate between battles
    # Cargo (kT; colonists count against this via COLONISTS_PER_KT)
    cargo_capacity: int = 0
    is_colonizer: bool = False
    mine_laying: int = 0  # mines deposited per turn while laying
    mine_type: str = "standard"  # kind of field this design's dispensers lay
    mining_rate: int = 0  # kT of ore dug per turn while remote mining
    # Bombing aggregates (M6): population kill fraction per run (normal /
    # smart channels), minimum colonists killed, installations destroyed.
    bomb_kill_pct: float = 0.0
    bomb_smart_pct: float = 0.0
    bomb_min_kill: int = 0
    bomb_installations: int = 0
    # Build cost
    cost_resources: int = 20
    cost_ironium: int = 0
    cost_boranium: int = 0
    cost_germanium: int = 0
    # Tech levels required to build, e.g. {"weapons": 2}
    tech_requirements: Dict[str, int] = field(default_factory=dict)

    @property
    def attack(self) -> int:
        """Total attack across weapon kinds (bombardment, "is armed" checks)."""
        return self.beam_attack + self.torpedo_attack

    def batteries(self) -> List[WeaponBattery]:
        """The design's weapon batteries, backfilled for pre-M5 designs.

        Legacy designs carry only the beam/torpedo aggregates; they map to
        one short-range beam battery and one long-range torpedo battery
        (ranges 1 and 3, matching the pre-range-class combat behavior).
        """
        if self.weapons:
            return self.weapons
        batteries = []
        if self.beam_attack > 0:
            batteries.append(WeaponBattery("beam", 1, self.beam_attack))
        if self.torpedo_attack > 0:
            batteries.append(
                WeaponBattery("torpedo", 3, self.torpedo_attack, self.torpedo_accuracy)
            )
        return batteries

    @property
    def hit_points(self) -> int:
        """Total damage capacity at the start of a battle."""
        return self.armor + self.shields

    @property
    def is_bomber(self) -> bool:
        """Whether this design can bomb planets."""
        return (
            self.bomb_kill_pct > 0
            or self.bomb_smart_pct > 0
            or self.bomb_min_kill > 0
            or self.bomb_installations > 0
        )


@dataclass
class WaypointTask:
    """A task a fleet performs on reaching a waypoint.

    ``kind`` is ``"colonize"``, ``"transfer"``, ``"invade"``, or
    ``"remote_mine"``. ``planet_id`` is the planet acted on at the
    waypoint. For transfers the cargo fields use the same sign convention
    as :class:`TransferCargoOrder`: positive loads from planet to fleet,
    negative unloads; invasions read ``colonists`` as the landing force.
    ``remote_mine`` needs no payload — it switches the fleet's robots on
    for the world it just reached.
    """

    kind: str
    planet_id: int = 0
    ironium: int = 0
    boranium: int = 0
    germanium: int = 0
    colonists: int = 0


@dataclass
class Waypoint:
    """One leg of a fleet's route: a target point and the warp to reach it."""

    x: float
    y: float
    warp_speed: int = 6
    # Optional task performed on arrival (colonize/transfer); None = move only.
    task: Optional[WaypointTask] = None


@dataclass
class Ship:
    """An individual ship in a fleet."""

    id: int
    design_id: int
    fuel: int = 100
    # Cargo (kT of minerals; colonists as individuals)
    cargo_ironium: int = 0
    cargo_boranium: int = 0
    cargo_germanium: int = 0
    cargo_colonists: int = 0
    # Accumulated combat damage
    damage: int = 0


@dataclass
class Fleet:
    """A fleet of ships."""

    id: int
    name: str
    owner_id: int
    x: float
    y: float
    ships: List[Ship] = field(default_factory=list)
    # Movement: an ordered route. The active leg is waypoints[0], popped on
    # arrival; an empty list means the fleet is stationary.
    waypoints: List[Waypoint] = field(default_factory=list)
    # When True and stationary, the fleet deposits mines every turn.
    laying_mines: bool = False
    # When True and stationary over an uninhabited planet, the fleet's
    # mining robots dig ore onto that planet's surface every turn.
    remote_mining: bool = False
    # How this fleet behaves in combat (persists until changed by order).
    battle_plan: BattlePlan = field(default_factory=BattlePlan)

    def distance_to(self, x: float, y: float) -> float:
        """Calculate distance to a point."""
        return ((self.x - x) ** 2 + (self.y - y) ** 2) ** 0.5

    def is_moving(self) -> bool:
        """Check if fleet has a route to follow."""
        return len(self.waypoints) > 0

    def get_fuel_cost(
        self,
        distance: float,
        warp: int,
        designs: Dict[int, ShipDesign],
        colonists_per_kt: int = 100,
        divisor: int = 25000,
        usage_multiplier: float = 1.0,
    ) -> int:
        """Fuel for traveling a distance at the given warp.

        Per ship: ``distance * usage[warp] * (dry mass + cargo kT) / divisor``,
        where ``usage`` is the design's per-warp engine curve (a zero entry =
        free travel, ramscoops). Designs without a curve fall back to
        ``warp² * 10 * warp_efficiency``. ``colonists_per_kt`` / ``divisor``
        mirror ``rules.COLONISTS_PER_KT`` / ``rules.FUEL_COST_DIVISOR``
        (passed in so the models layer stays rules-free).
        """
        if warp <= 0 or distance <= 0:
            return 0
        total = 0.0
        for s in self.ships:
            design = designs.get(s.design_id, ShipDesign(0, "default"))
            if design.fuel_usage and warp <= len(design.fuel_usage):
                usage = design.fuel_usage[warp - 1]
            else:
                usage = warp * warp * 10 * design.warp_efficiency
            cargo_kt = (
                s.cargo_ironium
                + s.cargo_boranium
                + s.cargo_germanium
                + -(-s.cargo_colonists // colonists_per_kt)
            )
            total += distance * usage * (design.mass + cargo_kt)
        return -(-int(total * usage_multiplier) // divisor)  # ceil

    def get_total_fuel(self) -> int:
        """Get total fuel across all ships."""
        return sum(ship.fuel for ship in self.ships)

    def get_scanner_range(self, designs: Dict[int, ShipDesign]) -> float:
        """Get the best scanner range in the fleet."""
        if not self.ships:
            return 0.0
        return max(
            designs.get(ship.design_id, ShipDesign(0, "default")).scanner_range
            for ship in self.ships
        )

    def get_penetrating_range(self, designs: Dict[int, ShipDesign]) -> float:
        """Best penetrating-scanner range in the fleet."""
        if not self.ships:
            return 0.0
        return max(
            designs.get(ship.design_id, ShipDesign(0, "default")).penetrating_range
            for ship in self.ships
        )

    def get_tachyon(self, designs: Dict[int, ShipDesign]) -> float:
        """Best tachyon-detector strength in the fleet."""
        if not self.ships:
            return 0.0
        return max(
            designs.get(ship.design_id, ShipDesign(0, "default")).tachyon
            for ship in self.ships
        )

    def get_cloak(self, designs: Dict[int, ShipDesign]) -> float:
        """Fleet cloaking: the WEAKEST ship sets it.

        Cloaking hides a fleet as a whole, so one uncloaked hull travelling
        along gives the whole group away.
        """
        if not self.ships:
            return 0.0
        return min(
            designs.get(ship.design_id, ShipDesign(0, "default")).cloak
            for ship in self.ships
        )

    def get_mining_rate(self, designs: Dict[int, ShipDesign]) -> int:
        """Total kT of ore the fleet's robots dig per turn."""
        return sum(
            designs.get(s.design_id, ShipDesign(0, "default")).mining_rate
            for s in self.ships
        )

    def consume_fuel(self, amount: int) -> None:
        """Consume fuel from ships in the fleet."""
        remaining = amount
        for ship in self.ships:
            if remaining <= 0:
                break
            consumed = min(ship.fuel, remaining)
            ship.fuel -= consumed
            remaining -= consumed

    def add_fuel(self, amount: int, designs: Dict[int, ShipDesign]) -> int:
        """Distribute fuel into ships up to design capacity; returns overflow."""
        remaining = amount
        for ship in self.ships:
            if remaining <= 0:
                break
            capacity = designs.get(
                ship.design_id, ShipDesign(0, "default")
            ).fuel_capacity
            space = max(0, capacity - ship.fuel)
            added = min(space, remaining)
            ship.fuel += added
            remaining -= added
        return remaining

    def get_cargo_capacity(self, designs: Dict[int, ShipDesign]) -> int:
        """Total cargo capacity (kT) across all ships."""
        return sum(
            designs.get(s.design_id, ShipDesign(0, "default")).cargo_capacity
            for s in self.ships
        )

    def get_cargo_used(self, colonists_per_kt: int) -> int:
        """Cargo space (kT) currently used across all ships."""
        used = 0
        for s in self.ships:
            used += s.cargo_ironium + s.cargo_boranium + s.cargo_germanium
            # Round colonists up to whole kT
            used += -(-s.cargo_colonists // colonists_per_kt)
        return used

    def get_total_cargo(self) -> Dict[str, int]:
        """Total carried cargo by kind."""
        return {
            "ironium": sum(s.cargo_ironium for s in self.ships),
            "boranium": sum(s.cargo_boranium for s in self.ships),
            "germanium": sum(s.cargo_germanium for s in self.ships),
            "colonists": sum(s.cargo_colonists for s in self.ships),
        }
