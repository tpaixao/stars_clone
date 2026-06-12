# Plan: User-Designed Ships (Hulls + Components)

Status: planned, not started. Sized like milestone M2 (one solid milestone).

## Context

Today ships come from a static 6-design catalog (`engine/designs.py`) gated by
tech levels — a documented MVP simplification. This plan replaces it with the
Stars! model: fixed **hulls** (chassis) unlocked by tech, with typed **slots**
the player fills from a **component** catalog. The engine's lucky seam makes
this tractable: combat/economy/movement/scanner only ever read *aggregate*
stats off `ShipDesign` (attack, hit_points, cargo, fuel, scanner_range,
costs, is_colonizer). User designs therefore **compile down to the existing
`ShipDesign` shape** and those systems do not change.

## Core decisions (settled here, not during coding)

1. **Designs compile to aggregates.** New pure function
   `compile_design(hull, slot_fills) -> ShipDesign`. Combat, production,
   movement, scanning stay untouched.
2. **Ownership = `owner_id` on `ShipDesign`** (None = shared/starter).
   `game.ship_designs` stays one global `Dict[int, ShipDesign]` with a
   `next_design_id` allocator on GameState — minimal churn vs. per-player
   dicts. Production/build validation checks ownership.
3. **Fog of war: battle-scan rule.** Enemies' design *names + hull type* are
   visible whenever the fleet is scanned; full aggregate stats are revealed
   only after you've met that design in combat. `Player.known_enemy_designs:
   Set[int]`; combat adds every participating design id to every
   participant's set. (Fallback if this drags: always reveal aggregates of
   scanned designs — one-line change, decide at D2.)
4. **Designs are immutable once created** (Stars!-style). Delete allowed only
   while no ships use the design. Cap: 16 designs per player.
5. **View changes are additive.** `ship_designs` keeps existing semantics
   (designs you may see: own + known enemy, with `available` flag); new
   top-level `hulls` and `components` catalogs (with availability) are added.
   Web and bot keep working mid-migration.
6. **Propulsion tech finally matters.** Engines are propulsion-gated and
   carry `warp_efficiency`; fleet fuel cost becomes
   `int(distance * warp² / 10 * efficiency)` using the **worst** efficiency
   among the fleet's ships. This is a deliberate movement-behavior change;
   existing fuel tests get updated alongside.

## Slot types and rules

`engine` · `weapon` · `defense` · `electronics` · `mechanical` · `general`

- Every design must fill **all engine slots**; other slots may stay empty.
- `general` accepts any non-engine component.
- Colony hull must mount a Colonization Module (validated at creation).
- Validation at `CreateDesignOrder` time: hull tech met, every component's
  tech met, slot types/counts respected, design cap not exceeded.

## Hull catalog (replaces the 6 static designs)

| Hull      | Tech req            | Base hp | Base fuel | Slots                                            | Base cost res/Fe/Bo/Ge |
|-----------|---------------------|---------|-----------|--------------------------------------------------|------------------------|
| Scout     | —                   | 10      | 50        | 1 engine, 1 electronics, 1 general               | 8/4/2/2                |
| Colony    | constr 1            | 20      | 150       | 1 engine, 1 mechanical, 1 general                | 20/10/5/10             |
| Freighter | constr 2            | 30      | 200       | 1 engine, 2 mechanical, 1 general                | 18/12/2/5              |
| Frigate   | weap 2              | 40      | 100       | 1 engine, 2 weapon, 1 defense, 1 general         | 25/12/8/4              |
| Destroyer | weap 4 + constr 3   | 80      | 150       | 1 engine, 3 weapon, 2 defense, 1 electronics     | 45/22/15/7             |
| Cruiser   | weap 7 + constr 6   | 200     | 250       | 2 engine, 4 weapon, 3 defense, 1 electronics, 1 general | 90/45/30/14    |

All hulls have base scanner range 25 (a fitted scanner overrides it).

## Component catalog (initial ~20)

Engines (propulsion-gated; efficiency multiplies fuel cost, lower = better):

| Component           | Tech    | Effect                  | Cost res/Fe/Bo/Ge |
|---------------------|---------|-------------------------|-------------------|
| Settler's Delight   | prop 0  | eff 1.0                 | 4/2/0/2           |
| Long Hump 6         | prop 1  | eff 0.85, +20 fuel      | 8/4/0/3           |
| Daddy Long Legs     | prop 3  | eff 0.70, +40 fuel      | 16/8/0/6          |
| Trans-Galactic Drive| prop 6  | eff 0.50, +80 fuel      | 32/14/0/12        |

Weapons (weapons-gated; attack adds up):

| Component      | Tech   | Attack | Cost        |
|----------------|--------|--------|-------------|
| Laser          | weap 0 | 5      | 5/0/4/0     |
| X-Ray Laser    | weap 2 | 10     | 9/0/7/0     |
| Beta Torpedo   | weap 4 | 18     | 15/2/11/0   |
| Delta Torpedo  | weap 6 | 30     | 24/3/16/0   |
| Heavy Blaster  | weap 8 | 50     | 40/5/25/0   |

Defense — armor is construction-gated, shields electronics-gated; both add
hit_points in MVP (shields-as-hp is a documented simplification):

| Component          | Tech     | +hp | Cost       |
|--------------------|----------|-----|------------|
| Tritanium Armor    | constr 0 | 15  | 5/5/0/0    |
| Carbonic Armor     | constr 3 | 35  | 10/9/0/0   |
| Neutronium Armor   | constr 6 | 70  | 20/15/0/0  |
| Mole-skin Shield   | elec 1   | 10  | 4/0/0/3    |
| Wolverine Shield   | elec 4   | 30  | 9/0/0/7    |
| Bear Neutrino Shield | elec 7 | 60  | 18/0/0/13  |

Electronics (scanner range: best fitted wins):

| Component   | Tech   | Range | Cost      |
|-------------|--------|-------|-----------|
| Bat Scanner | elec 0 | 30    | 3/0/0/2   |
| Rhino       | elec 2 | 60    | 6/0/0/5   |
| Mole        | elec 4 | 90    | 12/0/0/9  |
| Eagle Eye   | elec 6 | 130   | 24/0/0/16 |

Mechanical:

| Component            | Tech     | Effect                        | Cost      |
|----------------------|----------|-------------------------------|-----------|
| Cargo Pod            | constr 0 | +70 kT cargo                  | 5/5/0/1   |
| Super Cargo Pod      | constr 3 | +200 kT cargo                 | 12/10/0/3 |
| Fuel Tank            | prop 0   | +60 fuel                      | 4/3/0/0   |
| Colonization Module  | constr 1 | is_colonizer, +50 kT cargo    | 15/5/2/8  |

Compiled aggregates: `attack = Σ weapons`; `hit_points = hull + Σ defense`;
`cargo = Σ mech cargo`; `fuel = hull + Σ engine/tank bonuses`;
`scanner = max(25, best scanner)`; `warp_efficiency = best engine on the
ship`; `cost = hull + Σ components`; `is_colonizer = has Colonization Module`.

Starter design: every player begins with one shared compiled Scout
("Pathfinder": Scout hull + Settler's Delight + Bat Scanner + Fuel Tank).
Everything else is player-created. Balance numbers live in the catalogs
(`engine/shipyard.py`), referenced from `rules.py` style — one place.

## Implementation milestones

**D1 — Engine: hulls, components, compile, orders** (the bulk)
- New `models/design.py`: `Hull`, `Component`, slot-type constants;
  `ShipDesign` gains `owner_id`, `hull_id`, `slot_fills` (kept alongside the
  compiled aggregate fields).
- New `engine/shipyard.py`: HULLS + COMPONENTS catalogs, `compile_design()`,
  `validate_design()` (slot rules, tech, cap, engine required, colony module
  rule).
- `GameState.next_design_id`; `create_new_game` grants the starter Scout;
  `engine/designs.py` retired (its tests move to shipyard tests).
- New orders + handlers: `CreateDesignOrder(name, hull_id, slot_fills)`,
  `DeleteDesignOrder(design_id)` (only if unused).
- Movement fuel cost uses worst-ship `warp_efficiency` (update fuel tests).
- Serializer: design round-trip grows hull/slots/owner; hull+component
  catalogs in the view behind availability flags.
- Tests: compile correctness per stat, slot validation matrix, order
  validate/execute, cap, delete-in-use rejection, roundtrip, determinism
  still green.

**D2 — Fog of war: battle-scan**
- `Player.known_enemy_designs: Set[int]` (serialized); combat registers all
  participating design ids with all participants.
- View: own designs full; enemy designs in `ship_designs` show name +
  hull only (stats zeroed) until known, full aggregates after.
- Server `schemas.py` mirror + contract test + `npm run gen:api`.

**D3 — Bot: template designer**
- `stars_bot` gains role recipes (scout / colonizer / freighter / warship):
  pick best available hull for the role, fill slots greedily (best engine,
  best weapon in weapon slots, armor in defense, scanner in electronics).
  Each turn: if a strictly better warship/colonizer compile exists and the
  design cap allows, stage `CreateDesignOrder`, then build the newest design.
- Gate: 2-bot self-play still reaches a finished game ≤150 turns; add a bot
  unit test that tech 7/6 yields a Cruiser-hull design.

**D4 — Web: ship designer UI** (largest single chunk)
- New `DesignerPanel`: hull picker (filtered by tech) → slot grid rendered
  from the hull layout → per-slot component dropdown (filtered by slot type
  + tech) → live compiled-stats and cost preview (client calls nothing: the
  compile preview comes from a tiny TS port of the aggregate sums, *or* —
  preferred — a `POST /api/games/{id}/preview-design` endpoint so the engine
  stays the single source of truth; pick the endpoint).
- Designs list panel (own designs, delete-if-unused); PlanetPanel production
  buttons switch to `my_designs`.
- Gates: `tsc --noEmit`, `npm run build`, manual smoke: design a Frigate
  variant, build it, fight with it.

**D5 — Balance + docs**
- Self-play across ≥5 seeds; tune component numbers (they're guesses).
- Update README + CLAUDE.md (remove "static catalog" from simplifications;
  document slot rules and the battle-scan rule).

## Risks / open edges

- **View consumers move in lockstep** — mitigated by keeping `ship_designs`
  additive (D2 changes only what's *inside* enemy entries).
- **Old saves / mid-plan tests**: design dicts without `hull_id` deserialize
  as legacy aggregates (serializer defaults), so D1 can land without D2–D4.
- **Fuel-cost change** shifts early-game pacing; watch scout ranges in D5.
- **Bot design churn**: cap recipe re-evaluation (e.g. only when a tech level
  changed) so it doesn't burn its 16-design budget on marginal upgrades.
- Shields-as-hp and no per-component damage (Stars! tracked armor vs shields
  separately) are accepted MVP-level simplifications — note them in README.
