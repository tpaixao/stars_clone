"""Mass drivers and mineral packets (M8).

A planet with a **mass driver** can hurl surface minerals at any other
planet. The packet flies at the driver's warp rating, covering ``warp²``
LY per turn like a fleet, and resolves when it reaches the target:

- **Caught** when the receiving planet's own driver is rated at least as
  fast as the packet was thrown: the whole load lands on the surface.
- **Struck** otherwise. Over-speed packets hit like a meteor — colonists
  die in proportion to the excess speed and the mass, defenses are
  shattered, and only ``PACKET_IMPACT_RECOVERY`` of the cargo is dug back
  out of the crater. An *uninhabited* target simply collects the debris.

The Packet Physics (PP) trait builds better drivers (see
``rules.PP_DRIVER_BONUS_WARP``) and takes no damage catching its own
over-speed packets.
"""

from __future__ import annotations

from typing import Optional

from ..models.events import GameEvent
from ..models.galaxy import Planet
from ..models.packet import MineralPacket
from . import rules
from .game import GameState

MINERALS = ("ironium", "boranium", "germanium")


def driver_warp(game: GameState, planet: Planet) -> int:
    """Warp rating of a planet's mass driver (0 = no driver)."""
    if not planet.has_mass_driver:
        return 0
    owner = game.get_player(planet.owner_id) if planet.owner_id else None
    bonus = (
        rules.PP_DRIVER_BONUS_WARP
        if owner is not None and owner.race.prt == "PP"
        else 0
    )
    return rules.MASS_DRIVER_WARP + bonus


def _deposit(planet: Planet, packet: MineralPacket, fraction: float) -> int:
    """Land a fraction of a packet's cargo on a planet; returns kT landed."""
    landed = 0
    for mineral in MINERALS:
        amount = int(getattr(packet, mineral) * fraction)
        if amount <= 0:
            continue
        setattr(
            planet,
            f"surface_{mineral}",
            getattr(planet, f"surface_{mineral}") + amount,
        )
        landed += amount
    return landed


def _resolve_arrival(game: GameState, packet: MineralPacket) -> None:
    """Catch or crater a packet that has reached its target."""
    planet = game.galaxy.get_planet(packet.target_planet_id)
    if planet is None:
        return

    catch_warp = driver_warp(game, planet)
    receiver = game.get_player(planet.owner_id) if planet.owner_id else None
    friendly = planet.owner_id is not None and (
        planet.owner_id == packet.owner_id
        or (
            receiver is not None
            and receiver.relation_to(packet.owner_id) == "friend"
        )
    )

    if planet.owner_id is None:
        # Nobody home: the load simply scatters across the surface.
        landed = _deposit(planet, packet, rules.PACKET_IMPACT_RECOVERY)
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="packet_landed",
                text=(
                    f"A mineral packet scattered {landed} kT across "
                    f"{planet.name}."
                ),
                player_id=packet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        return

    if catch_warp >= packet.warp and friendly:
        landed = _deposit(planet, packet, 1.0)
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="packet_caught",
                text=f"{planet.name} caught a {landed} kT mineral packet.",
                player_id=planet.owner_id,
                x=planet.x,
                y=planet.y,
            )
        )
        if planet.owner_id != packet.owner_id:
            game.events.append(
                GameEvent(
                    turn=game.turn,
                    kind="packet_caught",
                    text=(
                        f"{planet.name} caught your {landed} kT mineral "
                        f"packet."
                    ),
                    player_id=packet.owner_id,
                    x=planet.x,
                    y=planet.y,
                )
            )
        return

    # Impact: excess speed over what the target can catch does the damage.
    excess = max(1, packet.warp - catch_warp)
    killed = int(
        packet.total_mass()
        * excess
        * rules.PACKET_IMPACT_KILL_PER_KT_WARP
    )
    defenses_lost = min(
        planet.defenses,
        int(packet.total_mass() * excess * rules.PACKET_IMPACT_DEFENSE_PER_KT_WARP),
    )
    planet.population = max(0, planet.population - killed)
    planet.defenses -= defenses_lost
    landed = _deposit(planet, packet, rules.PACKET_IMPACT_RECOVERY)

    text = (
        f"A mineral packet slammed into {planet.name}: {killed:,} colonists "
        f"killed, {defenses_lost} defenses destroyed, {landed} kT salvaged."
    )
    former_owner = planet.owner_id
    if planet.population <= 0:
        planet.owner_id = None
        planet.production_queue = []
        text = f"{planet.name} was annihilated by a mineral packet."

    for player_id in {former_owner, packet.owner_id}:
        if player_id is None:
            continue
        game.events.append(
            GameEvent(
                turn=game.turn,
                kind="packet_impact",
                text=text,
                player_id=player_id,
                x=planet.x,
                y=planet.y,
            )
        )


def process_packets(game: GameState) -> None:
    """Advance every packet warp² LY along its course, resolving arrivals."""
    remaining = []
    for packet in game.packets:
        planet = game.galaxy.get_planet(packet.target_planet_id)
        if planet is None:
            continue  # target vanished; so does the packet
        distance = packet.distance_to(planet.x, planet.y)
        reach = float(packet.warp * packet.warp)
        if distance <= reach:
            packet.x, packet.y = planet.x, planet.y
            _resolve_arrival(game, packet)
            continue
        ratio = reach / distance
        packet.x += (planet.x - packet.x) * ratio
        packet.y += (planet.y - packet.y) * ratio
        remaining.append(packet)
    game.packets = remaining


def launch_packet(
    game: GameState,
    source: Planet,
    target: Planet,
    ironium: int,
    boranium: int,
    germanium: int,
) -> Optional[MineralPacket]:
    """Throw a packet from ``source`` at ``target``, spending its minerals."""
    source.surface_ironium -= ironium
    source.surface_boranium -= boranium
    source.surface_germanium -= germanium
    packet = MineralPacket(
        id=game.allocate_packet_id(),
        owner_id=source.owner_id,
        x=source.x,
        y=source.y,
        target_planet_id=target.id,
        warp=driver_warp(game, source),
        ironium=ironium,
        boranium=boranium,
        germanium=germanium,
    )
    game.packets.append(packet)
    game.events.append(
        GameEvent(
            turn=game.turn,
            kind="packet_launched",
            text=(
                f"{source.name} hurled {packet.total_mass()} kT at "
                f"{target.name} at warp {packet.warp}."
            ),
            player_id=source.owner_id,
            x=source.x,
            y=source.y,
        )
    )
    return packet
