"""All game balance constants in one place.

Every tunable number in the engine lives here so balancing never requires
hunting through game logic.
"""

from __future__ import annotations

# --- Habitability / population ---
HAB_TOLERANCE = 50  # legacy default band half-width (kept for reference)
# Negative habitability (planet outside a race's band on some axis)
HOSTILITY_PER_CLICK = 0.5  # negative hab per click outside the band
MAX_HOSTILITY_PER_AXIS = 15.0
MAX_TOTAL_HOSTILITY = 45.0
# Extra death rate per point of negative habitability (on top of the base
# HOSTILE_WORLD_DEATH_RATE that applies to any hab <= 0 world)
HOSTILE_DEATH_PER_NEG_HAB = 0.001  # environment distance from ideal at which hab drops to 0
MAX_PLANET_POPULATION = 1_000_000  # population cap at 100% habitability
CROWDING_THRESHOLD = 0.25  # fraction of cap above which crowding slows growth
HOSTILE_WORLD_DEATH_RATE = 0.05  # pop lost per turn on hab-0 worlds
DEFAULT_GROWTH_RATE = 0.10  # max fractional growth per turn at hab 100

# --- Homeworld setup ---
HOMEWORLD_POPULATION = 250_000
HOMEWORLD_MINES = 10
HOMEWORLD_FACTORIES = 10
HOMEWORLD_SURFACE_MINERALS = 100  # kT of each mineral stockpiled at start

# --- Economy ---
COLONISTS_PER_RESOURCE = 1000  # 1 resource per 1000 colonists
COLONISTS_PER_FACTORY = 2500  # population needed to operate one factory
COLONISTS_PER_MINE = 1000  # population needed to operate one mine
MINERAL_DEPLETION_STEP = 100  # kT mined per point of concentration lost
MIN_MINERAL_CONCENTRATION = 1

# --- Production costs (resources, ironium, boranium, germanium) ---
MINE_COST = (5, 0, 0, 0)
FACTORY_COST = (10, 0, 0, 4)
DEFENSE_COST = (15, 5, 0, 0)

# --- Research ---
# (the canonical RESEARCH_FIELDS tuple lives in stars.models.player)
RESEARCH_BASE_COST = 50
RESEARCH_COST_FACTOR = 1.75
DEFAULT_RESEARCH_BUDGET_PCT = 15

# --- Cargo ---
COLONISTS_PER_KT = 100  # colonists per kT of cargo space

# --- Movement & fuel ---
# A fleet covers warp² LY per turn (the original Stars! speed curve). Fuel
# burned per ship = distance * engine usage[warp] * (dry mass + cargo kT)
# / FUEL_COST_DIVISOR; usage curves live on engine components in shipyard.py.
FUEL_COST_DIVISOR = 25000
IFE_FUEL_FACTOR = 0.85  # IFE races burn 15% less fuel

# --- Scanning & intel ---
PLANET_SCANNER_RANGE = 50.0  # flat scan range in LY from any populated planet
# Cloaking (M7): a scanner's effective range against a fleet is multiplied
# by (1 - effective cloak), where effective cloak = fleet cloak - the
# scanner's tachyon strength, clamped to this ceiling.
MAX_CLOAK = 0.95
# Planets also carry a penetrating scanner once they hold this many
# defenses (the original's planetary scanning grows with infrastructure).
PLANET_PENETRATING_RANGE = 0.0  # 0 = planets have no penetrating scan

# --- Remote mining (M7) ---
# Robots dig only uninhabited planets; each kT mined comes off the
# concentration the same way colonist mining does.
REMOTE_MINE_MIN_CONCENTRATION = 1

# --- Ship scrapping (M7) ---
# Fraction of a design's mineral cost recovered onto the planet's surface;
# scrapping at a planet with a starbase recovers more.
SCRAP_RECOVERY = 0.33
SCRAP_RECOVERY_STARBASE = 0.75

# --- Ship designs ---
DESIGN_CAP = 16  # maximum designs a player may have at once
# (hull/component stats live in engine/shipyard.py — the designer's catalogs)

# --- Combat ---
COMBAT_MAX_ROUNDS = 16
COMBAT_DAMAGE_VARIANCE = 0.2  # damage pool multiplied by uniform(1-v, 1+v)
# Battles open at this range and close by 1 each round (floor 0). A weapon
# battery fires while the battle range is <= its range class, so range-3
# torpedoes get the two opening rounds to themselves against range-1 beams
# (the generalization of the old fixed standoff rounds).
BATTLE_START_RANGE = 3
# Fleets on the "disengage" tactic withhold fire and escape the battle at
# the end of this round (1-based) if they are still alive.
DISENGAGE_ROUNDS = 2
TORPEDO_PIERCE_FRACTION = 0.5  # fraction of torpedo damage applied straight to armor
TORPEDO_ACCURACY_MIN = 0.20  # accuracy clamp after the computer/jammer duel
TORPEDO_ACCURACY_MAX = 0.95

# --- Planetary defenses (M6: coverage model) ---
# Tech-gated defense types: the planet uses the best type its owner's tech
# allows. Coverage = 1 - (1 - unit_coverage)^defenses, i.e. each defense
# unit independently stops its fraction of incoming ordnance.
DEFENSE_TYPES = (
    # (name, coverage per unit, tech requirements)
    ("SDI", 0.0099, {}),
    ("Missile Battery", 0.0199, {"energy": 5}),
    ("Laser Battery", 0.0239, {"energy": 10}),
    ("Planetary Shield", 0.0299, {"energy": 16}),
)
MAX_DEFENSES = 100  # defense units a planet can usefully build
SMART_BOMB_COVERAGE_FACTOR = 0.5  # smart bombs halve effective coverage

# --- Ground invasion ---
INVASION_DEFENSE_FACTOR = 0.75  # troops lost on landing = coverage * this
GROUND_DEFENSE_RATIO = 1.1  # each defending colonist is worth this many attackers
INVASION_INSTALLATION_SURVIVAL = 0.5  # mines/factories surviving a capture

# --- Terraforming ---
# Each terraform click moves one env axis 1 point toward the owner's ideal.
# Max total clicks per axis = min(biotechnology, paired field) * CLICKS_PER_TECH
# (+ the Total Terraforming LRT bonus). Pairings mirror the original:
# gravity<->propulsion, temperature<->energy, radiation<->weapons.
TERRAFORM_COST = (25, 0, 0, 0)  # resources, ironium, boranium, germanium
TERRAFORM_PAIRED_FIELD = {
    "gravity": "propulsion",
    "temperature": "energy",
    "radiation": "weapons",
}
TERRAFORM_CLICKS_PER_TECH = 2
TERRAFORM_TT_BONUS = 5  # extra clicks per axis with Total Terraforming
TERRAFORM_TT_COST_FACTOR = 0.7  # TT races terraform 30% cheaper

# --- Minefields ---
# Per-kind behavior (M7). "standard" reproduces the pre-M7 single type
# exactly, so old saves (which deserialize as standard) are unchanged.
MINE_TYPES = {
    "standard": {
        "safe_warp": 4,
        "hit_chance_per_ly": 0.03,
        "hit_damage": 100,
        "radius_per_sqrt": 1.0,
        "decay": 10,
        "strike_loss": 20,
        "detonatable": True,  # Space Demolition can blow these on command
    },
    # Heavy mines: smaller cloud, far more damage.
    "heavy": {
        "safe_warp": 4,
        "hit_chance_per_ly": 0.035,
        "hit_damage": 250,
        "radius_per_sqrt": 0.7,
        "decay": 15,
        "strike_loss": 25,
        "detonatable": False,
    },
    # Speed traps: barely scratch a hull but catch fast fleets and stop them.
    "speed_trap": {
        "safe_warp": 2,
        "hit_chance_per_ly": 0.06,
        "hit_damage": 20,
        "radius_per_sqrt": 1.3,
        "decay": 8,
        "strike_loss": 10,
        "detonatable": False,
    },
}
DEFAULT_MINE_TYPE = "standard"
# Legacy aliases (pre-M7 code/tests and the bot's mirrored constants read
# the standard type's numbers).
MINE_DECAY = MINE_TYPES["standard"]["decay"]
MINE_SAFE_WARP = MINE_TYPES["standard"]["safe_warp"]
MINE_HIT_CHANCE_PER_LY = MINE_TYPES["standard"]["hit_chance_per_ly"]
MINE_HIT_DAMAGE = MINE_TYPES["standard"]["hit_damage"]
MINE_RADIUS_PER_SQRT = MINE_TYPES["standard"]["radius_per_sqrt"]
MINE_STRIKE_LOSS = MINE_TYPES["standard"]["strike_loss"]
# Sweeping: a stationary fleet clears beam_attack * this many mines per
# turn from enemy fields it is sitting in (beams only — torpedoes and
# bombs cannot sweep).
MINE_SWEEP_PER_BEAM = 1.0
# Space Demolition (SD) PRT: lays denser fields and can blow them on command.
SD_MINE_LAYING_FACTOR = 2.0
DETONATION_DAMAGE = 300  # armor damage to every fleet inside a blown field

# --- Random events & the Mystery Trader (M8) ---
COMET_CHANCE = 0.02  # per turn
COMET_ENRICHMENT_RANGE = (10, 30)  # concentration points added
COMET_KILL_FRACTION = 0.15
DISCOVERY_CHANCE = 0.04  # per turn
DISCOVERY_AMOUNT_RANGE = (100, 500)  # kT found on the surface
TRADER_FIRST_TURN = 20  # no trader before this
TRADER_SPAWN_CHANCE = 0.03  # per turn while none is abroad
TRADER_WARP = 7  # the trader crosses warp² LY per turn
TRADER_MEET_RADIUS = 1.0
TRADER_PRICE = 200  # kT of minerals for one tech level

# --- Wormholes (M8) ---
WORMHOLE_ENTRY_RADIUS = 1.0  # LY within which a moving fleet is swept in
# Mouths keep this far from every planet, so arriving in orbit never means
# being swallowed; unstable mouths refuse drift steps that would break it.
# Comfortably above WORMHOLE_ENTRY_RADIUS, but small enough that a crowded
# galaxy still has room for a mouth.
WORMHOLE_MIN_PLANET_DISTANCE = 5.0
WORMHOLE_DRIFT = 8.0  # LY an unstable mouth wanders per turn
WORMHOLE_UNSTABLE_CHANCE = 0.4  # share of pairs that wander
WORMHOLE_PAIRS = {"small": 1, "medium": 2, "large": 4}

# --- Mass drivers & mineral packets (M8) ---
MASS_DRIVER_COST = (90, 30, 0, 20)  # resources, ironium, boranium, germanium
MASS_DRIVER_TECH = {"energy": 4}
MASS_DRIVER_WARP = 5  # packets are thrown (and caught) at this warp
PP_DRIVER_BONUS_WARP = 2  # Packet Physics builds faster drivers
PACKET_MIN_MASS = 10  # kT below which a driver will not bother
# Impact damage scales with cargo mass and the speed the target could not
# match; only part of the load survives the crater.
PACKET_IMPACT_KILL_PER_KT_WARP = 20
PACKET_IMPACT_DEFENSE_PER_KT_WARP = 0.02
PACKET_IMPACT_RECOVERY = 0.33

# --- Stargates ---
STARGATE_COST = (100, 20, 0, 40)
STARBASE_UPGRADE_MIN_FRACTION = 0.1  # resource floor when upgrading in place

# --- Ship repair (fraction of design armor healed per turn) ---
REPAIR_RATE_SPACE = 0.02  # stationary in deep space
REPAIR_RATE_PLANET = 0.05  # orbiting an owned planet
REPAIR_RATE_DOCK = 0.20  # orbiting an owned planet with a starbase
REPAIR_RATE_STARBASE = 0.10  # the starbase itself  # resources, ironium, boranium, germanium
STARGATE_RANGE = 150.0  # max LY between two gates for a jump
STARGATE_TECH = {"propulsion": 4}  # tech required to build a stargate

# --- Victory & scoring ---
VICTORY_PLANET_FRACTION = 0.60  # default planet-share condition (M8 makes
# the whole victory table configurable per game — see models/victory.py)
SCORE_WEIGHTS = {
    "planet": 6,
    "population": 3,  # per SCORE_POPULATION_DIVISOR colonists
    "resources": 1,
    "tech_level": 2,
    "starbase": 3,
    "capital_ship": 2,
}
SCORE_POPULATION_DIVISOR = 10_000
SCORE_HISTORY_LIMIT = 400  # turns of public score history kept in a save
