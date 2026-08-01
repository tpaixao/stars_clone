"""Preset race documents for AI players.

Plain contract dicts (the bot never imports the engine). Each preset must
stay valid under the engine's race wizard budget — the server test
``test_ai_preset_races_are_wizard_valid`` enforces it.
"""

AI_PRESETS = [
    # Frugal expansionists: efficient engines and slightly faster growth,
    # paid for with narrower comfort bands.
    {
        "name": "Vulcanoids",
        "gravity_low": 20,
        "gravity_high": 80,
        "temperature_low": 20,
        "temperature_high": 80,
        "growth_rate": 0.12,
        "lrts": ["IFE"],
        "research_cost_multipliers": {"weapons": 0.75},
    },
    # Swarm economy: fast growth and rich mining out of very picky worlds.
    {
        "name": "Hivemind",
        "gravity_low": 30,
        "gravity_high": 70,
        "temperature_low": 30,
        "temperature_high": 70,
        "radiation_low": 30,
        "radiation_high": 70,
        "growth_rate": 0.15,
        "mine_output": 1.5,
    },
]
