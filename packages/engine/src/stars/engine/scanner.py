"""Scanner and visibility calculations.

Intel model (M7):

- Every owned planet and fleet is a **scanner source** with a normal range
  and, for ships carrying one, a **penetrating** range. Normal range spots
  planets and fleets — for a planet that means who owns it and roughly how
  many people live there. Reading a world's *internals* (mines, factories,
  defenses, stockpiles, what it is building) needs a **penetrating**
  scanner in range; the serializer applies the three detail levels
  (full / surface / remembered survey) from this result.
- **Cloaking** shrinks the range at which a fleet is detected: a source's
  effective range against a fleet is multiplied by ``1 - effective cloak``,
  where the effective cloak is the fleet's cloak minus the *detecting*
  source's tachyon strength. A fleet's cloak is set by its weakest ship
  (see ``Fleet.get_cloak``), so tucking an uncloaked hull into a cloaked
  fleet gives the whole group away.
- A **penetrating** sweep also pierces cloaks outright: any fleet inside
  that (shorter) range is seen no matter how well hidden. Cloaking still
  works at a distance; it just cannot slip past a penetrating scanner up
  close, which makes pen scanners the short-range counter-intel tool
  next to the tachyon detector's range-restoring one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Set, Dict

from ..models.galaxy import Galaxy, Planet
from ..models.fleet import Fleet, ShipDesign
from ..models.minefield import Minefield
from ..models.player import Player
from . import rules
from .minefields import minefield_radius


@dataclass
class ScanSource:
    """One scanning platform: a planet or fleet the player owns."""

    x: float
    y: float
    range: float = 0.0
    penetrating_range: float = 0.0
    tachyon: float = 0.0

    def detects_fleet(self, fleet: Fleet, cloak: float) -> bool:
        """Whether this source picks up a fleet at its cloak level.

        Inside the penetrating range nothing stays hidden: a penetrating
        sweep reads straight through a cloak. Because that range is the
        shorter of the two, cloaking still hides a fleet at a distance —
        it just cannot sneak past a penetrating scanner up close.
        """
        distance = fleet.distance_to(self.x, self.y)
        if distance <= self.penetrating_range:
            return True
        effective_cloak = max(0.0, min(rules.MAX_CLOAK, cloak - self.tachyon))
        return distance <= self.range * (1.0 - effective_cloak)


@dataclass
class ScanResult:
    """Result of scanning for a player."""

    # Fully visible (owned or in scanner range)
    visible_planets: List[Planet]
    visible_fleets: List[Fleet]
    # Planet IDs that are known but not currently visible
    known_planet_ids: Set[int]
    # Minefields the player can see (own + any detected in range)
    visible_minefields: List[Minefield] = None
    # Planets a penetrating scanner reaches: their internals are readable
    penetrating_planet_ids: Set[int] = field(default_factory=set)

    def __post_init__(self) -> None:
        if self.visible_minefields is None:
            self.visible_minefields = []


class Scanner:
    """Handles visibility and scanning calculations."""

    def __init__(self, ship_designs: Dict[int, ShipDesign]):
        self.ship_designs = ship_designs

    def get_planet_scanner_range(self, planet: Planet, player: Player) -> float:
        """Get scanner range from an owned planet.

        Any populated planet has built-in scanners with a flat range.
        """
        if planet.owner_id != player.id or planet.population <= 0:
            return 0.0
        return player.get_scanner_range(rules.PLANET_SCANNER_RANGE)

    def get_fleet_scanner_range(self, fleet: Fleet, player: Player) -> float:
        """Get scanner range from a fleet."""
        if fleet.owner_id != player.id:
            return 0.0
        base_range = fleet.get_scanner_range(self.ship_designs)
        return player.get_scanner_range(base_range)

    def fleet_cloak(self, fleet: Fleet) -> float:
        """How well a fleet is hidden (0 = plain sight)."""
        return fleet.get_cloak(self.ship_designs)

    def calculate_visibility(
        self,
        galaxy: Galaxy,
        fleets: List[Fleet],
        player: Player,
        minefields: List[Minefield] = None,
    ) -> ScanResult:
        """Calculate what a player can see.

        Visibility comes from:
        1. Owned planets (always visible)
        2. Owned fleets (always visible)
        3. Other objects within scanner range of owned planets/fleets,
           reduced by the target's cloaking (fleets) and extended by
           penetrating scanners (planets).
        """
        visible_planets: List[Planet] = []
        visible_fleets: List[Fleet] = []
        known_planet_ids = set(player.known_planets)
        sources: List[ScanSource] = []

        # Add owned planets as scanner sources
        for planet in galaxy.planets:
            if planet.owner_id == player.id:
                visible_planets.append(planet)
                known_planet_ids.add(planet.id)
                range_ly = self.get_planet_scanner_range(planet, player)
                if range_ly > 0:
                    sources.append(
                        ScanSource(
                            planet.x,
                            planet.y,
                            range=range_ly,
                            penetrating_range=rules.PLANET_PENETRATING_RANGE,
                        )
                    )

        # Add owned fleets as scanner sources
        for fleet in fleets:
            if fleet.owner_id == player.id:
                visible_fleets.append(fleet)
                range_ly = self.get_fleet_scanner_range(fleet, player)
                penetrating = fleet.get_penetrating_range(self.ship_designs)
                tachyon = fleet.get_tachyon(self.ship_designs)
                if range_ly > 0 or penetrating > 0:
                    sources.append(
                        ScanSource(
                            fleet.x,
                            fleet.y,
                            range=range_ly,
                            penetrating_range=penetrating,
                            tachyon=tachyon,
                        )
                    )

        # Scan for other planets. Either range makes a planet visible;
        # penetrating range additionally unlocks its internals, so every
        # source is checked (no early break).
        penetrating_ids: Set[int] = set()
        for planet in galaxy.planets:
            if planet.owner_id == player.id:
                continue  # Already added
            seen = False
            for source in sources:
                distance = planet.distance_to(source.x, source.y)
                if distance <= source.penetrating_range:
                    penetrating_ids.add(planet.id)
                    seen = True
                elif distance <= source.range:
                    seen = True
            if seen:
                visible_planets.append(planet)
                known_planet_ids.add(planet.id)

        # Scan for other fleets (cloaking applies; penetrating scanners
        # read planets, not ships)
        for fleet in fleets:
            if fleet.owner_id == player.id:
                continue  # Already added
            cloak = self.fleet_cloak(fleet)
            for source in sources:
                if source.detects_fleet(fleet, cloak):
                    visible_fleets.append(fleet)
                    break

        # Minefields: own fields always visible; other players' fields are
        # detected when a scanner reaches their edge (range plus radius).
        visible_minefields: List[Minefield] = []
        for mine_field in minefields or []:
            if mine_field.owner_id == player.id:
                visible_minefields.append(mine_field)
                continue
            reach = minefield_radius(mine_field.num_mines, mine_field.kind)
            for source in sources:
                if mine_field.distance_to(source.x, source.y) <= source.range + reach:
                    visible_minefields.append(mine_field)
                    break

        return ScanResult(
            visible_planets=visible_planets,
            visible_fleets=visible_fleets,
            known_planet_ids=known_planet_ids,
            visible_minefields=visible_minefields,
            penetrating_planet_ids=penetrating_ids,
        )

    def update_player_knowledge(
        self, player: Player, scan_result: ScanResult
    ) -> None:
        """Update player's known objects based on scan results."""
        player.known_planets = scan_result.known_planet_ids
        # Fleets are only tracked while visible, not persistent
