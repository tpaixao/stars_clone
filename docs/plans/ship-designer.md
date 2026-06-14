# Plan: User-Designed Ships (Hulls + Components)

Status: **implemented** (D1–D6, 2026-06-13). Deviations from the plan as
written: torpedo attack tuned down in the D6 balance pass (Beta 18→15,
Delta 30→25 — at the planned values a pure-torpedo fleet won ~100% of
equal-cost mirror matches); the legacy `attack`/`hit_points` fields were
retired from views at D1 already (kept as derived model properties and as
serializer read-fallbacks for old saves).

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
7. **Beams vs torpedoes are mechanically different** (restores the original
   game's central weapons tradeoff — see the Combat section): weapons have a
   `kind` (beam/torpedo), torpedoes fire during a standoff window before
   beams engage and pierce shields but suffer an accuracy penalty, and
   defense splits into shield/armor layers (shields regenerate between
   battles, armor damage persists).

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

Weapons (weapons-gated). `kind` drives combat behavior; beams are cheaper
per point of damage, torpedoes pay for range and shield-piercing:

| Component      | Tech   | Kind    | Attack | Accuracy | Cost        |
|----------------|--------|---------|--------|----------|-------------|
| Laser          | weap 0 | beam    | 5      | —        | 5/0/4/0     |
| X-Ray Laser    | weap 2 | beam    | 10     | —        | 9/0/7/0     |
| Beta Torpedo   | weap 4 | torpedo | 18     | 0.65     | 18/2/13/0   |
| Delta Torpedo  | weap 6 | torpedo | 30     | 0.75     | 30/3/20/0   |
| Heavy Blaster  | weap 8 | beam    | 50     | —        | 40/5/25/0   |

Defense — two distinct layers. Armor (construction-gated) is permanent hit
points; shields (electronics-gated) absorb damage first and **fully
regenerate between battles**:

| Component          | Tech     | Layer  | +hp | Cost       |
|--------------------|----------|--------|-----|------------|
| Tritanium Armor    | constr 0 | armor  | 15  | 5/5/0/0    |
| Carbonic Armor     | constr 3 | armor  | 35  | 10/9/0/0   |
| Neutronium Armor   | constr 6 | armor  | 70  | 20/15/0/0  |
| Mole-skin Shield   | elec 1   | shield | 10  | 4/0/0/3    |
| Wolverine Shield   | elec 4   | shield | 30  | 9/0/0/7    |
| Bear Neutrino Shield | elec 7 | shield | 60  | 18/0/0/13  |

Electronics (scanner range: best fitted wins; computer/jammer feed the
torpedo accuracy duel — see Combat):

| Component       | Tech   | Effect                            | Cost      |
|-----------------|--------|-----------------------------------|-----------|
| Bat Scanner     | elec 0 | scanner 30                        | 3/0/0/2   |
| Rhino           | elec 2 | scanner 60                        | 6/0/0/5   |
| Battle Computer | elec 3 | +0.15 own-side torpedo accuracy   | 8/0/0/6   |
| Mole            | elec 4 | scanner 90                        | 12/0/0/9  |
| Jammer 20       | elec 5 | −0.15 enemy torpedo accuracy      | 10/0/0/8  |
| Eagle Eye       | elec 6 | scanner 130                       | 24/0/0/16 |

Mechanical:

| Component            | Tech     | Effect                        | Cost      |
|----------------------|----------|-------------------------------|-----------|
| Cargo Pod            | constr 0 | +70 kT cargo                  | 5/5/0/1   |
| Super Cargo Pod      | constr 3 | +200 kT cargo                 | 12/10/0/3 |
| Fuel Tank            | prop 0   | +60 fuel                      | 4/3/0/0   |
| Colonization Module  | constr 1 | is_colonizer, +50 kT cargo    | 15/5/2/8  |

Compiled aggregates: `beam_attack = Σ beams`; `torpedo_attack = Σ torpedoes`;
`torpedo_accuracy = best torpedo's base` (modified at battle time by
computers/jammers); `armor = hull base hp + Σ armor`; `shields = Σ shields`;
`cargo = Σ mech cargo`; `fuel = hull + Σ engine/tank bonuses`;
`scanner = max(25, best scanner)`; `warp_efficiency = best engine on the
ship`; `cost = hull + Σ components`; `is_colonizer = has Colonization Module`.
(The legacy `attack`/`hit_points` fields are kept as derived sums for
backward compatibility in views until D6 retires them.)

Starter design: every player begins with one shared compiled Scout
("Pathfinder": Scout hull + Settler's Delight + Bat Scanner + Fuel Tank).
Everything else is player-created. Balance numbers live in the catalogs
(`engine/shipyard.py`), referenced from `rules.py` style — one place.

## Combat: beams vs torpedoes

Restores the original game's central weapons tradeoff inside the existing
16-round pool-combat loop — no battle board needed. Beams = cheap, reliable,
devastating once engaged; torpedoes = expensive and unreliable, but they hit
first and bleed armor through shields.

Per-ship battle state: `shields_remaining` (starts at compiled `shields`,
reset at the start of every battle) and the existing persistent
`ship.damage`, which now counts **armor** damage only. A ship dies when
armor damage ≥ compiled armor.

Round structure (replaces the single damage pool):

1. **Standoff window — rounds 1–2:** only torpedo weapons fire (they
   outrange beams while the fleets close). Beams join from round 3.
2. Each side computes **two volleys** per round, both scaled by the existing
   `rng.uniform(0.8, 1.2)` variance:
   - **Beam volley** = Σ beam_attack. Applied weakest-ship-first, depleting
     a ship's `shields_remaining` before touching armor.
   - **Torpedo volley** = Σ torpedo_attack × accuracy. Accuracy = side's
     best torpedo base + best own-side Battle Computer bonus − best
     defending-side Jammer penalty, clamped to [0.20, 0.95]. Applied as an
     expected-value multiplier (no per-shot rolls — keeps tests simple;
     documented simplification). Damage splits **half vs shields, half
     directly vs armor** (shield-piercing).
3. Targeting, simultaneity, the 16-round cap, and the unarmed-survivors rule
   are unchanged.

Bombardment uses `beam_attack + torpedo_attack` (no accuracy/shield logic
planet-side). Constants (standoff rounds, pierce fraction, accuracy clamp,
computer/jammer values) live with the rest in `rules.py`/the catalogs.

Bot implication: when scanned enemy designs are shield-heavy, prefer
torpedo-armed recipes; pair a Battle Computer with torpedo designs and a
Jammer with beam designs (simple rule, revisit during balance).

## Web client: the designer UI

Entry point: a **"Ship Designer" button in the TurnBar** opens a full-screen
overlay (the map stays the home screen; the designer is a mode, like Stars!'
F4 dialog). Left rail = design list; main area = the design form.

```
┌──────────────────────────────────────────────────────────────────┐
│ Ship Designer                                          [✕ Close] │
├────────────────┬─────────────────────────────────────────────────┤
│ MY DESIGNS     │  Name [ Sabre MkII          ]                   │
│ ────────────── │  Hull [ Frigate ▾ ]   requires weap 2 ✓         │
│ ▸ Pathfinder   │                                                 │
│   scout · 3 in │  ┌─ENGINE──────┐ ┌─WEAPON──────┐ ┌─WEAPON─────┐ │
│   service      │  │ Long Hump 6 │ │ X-Ray Laser │ │ (empty)  ▾ │ │
│ ▸ Santa Maria  │  └─────────────┘ └─────────────┘ └────────────┘ │
│   colony · 1   │  ┌─DEFENSE─────┐ ┌─GENERAL─────────┐            │
│ ▸ Vendetta     │  │ Tritanium   │ │ Mole-skin Shield│            │
│   PENDING ⏳    │  └─────────────┘ └─────────────────┘            │
│                │                                                 │
│ [+ New design] │  beam 10 · torp 0 (acc —) · shields 10          │
│                │  armor 55 · cargo 0 · fuel 120                  │
│                │  scanner 25 · warp eff 0.85                     │
│                │  cost 51 res · 23 Fe · 15 Bo · 7 Ge             │
│                │                                                 │
│                │  [Create design]      ⚠ engine slot is empty    │
└────────────────┴─────────────────────────────────────────────────┘
```

**Slot grid.** Rendered directly from the selected hull's slot layout — one
card per slot, labeled with its type. Each card is a dropdown listing
`(empty)` plus every component that (a) fits the slot type (`general` =
anything non-engine) and (b) the player's tech allows; gated components
appear grayed with their requirement ("Jammer 20 — needs elec 5") so the
designer doubles as a tech-tree teaser. Switching hulls rebuilds the grid;
fills that are still slot-compatible carry over, the rest drop with a notice.

**Stat preview comes from the engine, not a TS port.** New endpoint
`POST /api/games/{id}/preview-design` (token-authed) takes
`{name, hull_id, slot_fills}` and returns
`{stats: compiled aggregates, cost, valid: bool, errors: [...]}` by calling
`shipyard.compile_design`/`validate_design` against the player's current
tech. The client debounces calls ~300 ms after any change and renders stats,
cost, and validation errors verbatim; **Create** is disabled while invalid.
This keeps the single-source-of-truth rule — the client never re-implements
compile math (same principle as `hab`/`mining_per_turn`).

**Design lifecycle in the UI.** Creating stages a `CreateDesignOrder` into
the normal staged-orders document — designs come into existence when the
turn processes, like every other action. The list therefore shows staged
designs with a **PENDING badge** (buildable next turn); production panels
can't queue them yet. This one-turn latency is the deliberate MVP tradeoff
for keeping design creation inside the deterministic order stream; if it
proves annoying, the D6 enhancement is letting `ProductionItem` reference a
design by *name* so a create + build can ship in the same orders document.

**Design list.** Each entry: name, hull, role icon, one-line compiled
summary, and ships-in-service count (client-side count of `design_id` across
`my_fleets`). **Delete** stages `DeleteDesignOrder`, disabled while any ship
uses the design (and for the shared starter). A 16/16 counter warns near the
design cap.

**Everything else touches lightly:**
- `PlanetPanel` production buttons switch from the global catalog to
  `my_designs` (non-pending), with the compiled cost in the button tooltip.
- `FleetPanel` ship rows show design name + hull; for enemy fleets, stats
  render as "unknown" until battle-scanned (D3 rule) — an intel hook, not a
  new screen.
- `ResearchPanel` unlock lists extend from designs to hulls + components
  automatically (same `tech_requirements` grouping already in place).
- No drag-and-drop, no mobile layout in MVP — dropdown-per-slot on desktop.

## Implementation milestones

**D1 — Engine: hulls, components, compile, orders** (the bulk)
- New `models/design.py`: `Hull`, `Component` (incl. weapon `kind` +
  `accuracy`, defense `layer`), slot-type constants; `ShipDesign` gains
  `owner_id`, `hull_id`, `slot_fills` and the split aggregates
  (beam/torpedo attack, shields/armor) alongside the legacy fields.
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

**D2 — Combat: beams vs torpedoes**
- `combat.py`: per-battle `shields_remaining`, standoff window (rounds 1–2
  torpedo-only), dual volleys with shield-first (beam) and half-pierce
  (torpedo) application, side-level accuracy duel (computer vs jammer),
  `ship.damage` redefined as armor-only damage.
- Bombardment switches to `beam_attack + torpedo_attack`.
- Tests: torpedo fleet beats equal-cost beam fleet at standoff parity but
  loses the long brawl; shields regenerate between battles; jammer/computer
  shift outcomes; determinism intact; constants in `rules.py`.

**D3 — Fog of war: battle-scan**
- `Player.known_enemy_designs: Set[int]` (serialized); combat registers all
  participating design ids with all participants.
- View: own designs full; enemy designs in `ship_designs` show name +
  hull only (stats zeroed) until known, full aggregates after.
- Server `schemas.py` mirror + contract test + `npm run gen:api`.

**D4 — Bot: template designer**
- `stars_bot` gains role recipes (scout / colonizer / freighter / warship):
  pick best available hull for the role, fill slots greedily (best engine,
  best weapon in weapon slots, armor in defense, scanner in electronics).
  Each turn: if a strictly better warship/colonizer compile exists and the
  design cap allows, stage `CreateDesignOrder`, then build the newest design.
- Gate: 2-bot self-play still reaches a finished game ≤150 turns; add a bot
  unit test that tech 7/6 yields a Cruiser-hull design. Weapon-mix rule:
  torpedo recipes vs shield-heavy enemies, beam recipes otherwise.

**D5 — Web: ship designer UI** (largest single chunk; full spec in the
"Web client: the designer UI" section above)
- Server side first: `POST /api/games/{id}/preview-design` endpoint
  (compile + validate against the player's tech, return stats/cost/errors)
  + schema + types regen.
- Designer overlay: design list rail (in-service counts, PENDING badges,
  cap counter, delete-if-unused), hull picker, slot grid with per-slot
  filtered dropdowns, debounced engine-backed stat/cost preview, Create
  disabled while invalid.
- Light touches: PlanetPanel builds from `my_designs`, FleetPanel shows
  hull + "unknown" enemy stats until battle-scanned, ResearchPanel unlock
  lists extend to hulls/components.
- Gates: `tsc --noEmit`, `npm run build`, manual smoke: design a Frigate
  variant, build it, fight with it. Designer shows beam/torpedo stats and
  shields/armor separately in the compiled preview.

**D6 — Balance + docs**
- Self-play across ≥5 seeds; tune component numbers (they're guesses) —
  especially the beam-vs-torpedo cost ratio: neither pure strategy should
  win >70% of mirror-tech matches.
- Retire the legacy `attack`/`hit_points` derived fields from views.
- Update README + CLAUDE.md (remove "static catalog" and "shields-as-hp"
  from simplifications; document slot rules, battle-scan, and the
  beam/torpedo model).

## Risks / open edges

- **View consumers move in lockstep** — mitigated by keeping `ship_designs`
  additive (D3 changes only what's *inside* enemy entries).
- **Old saves / mid-plan tests**: design dicts without `hull_id` deserialize
  as legacy aggregates (serializer defaults), so D1 can land without D2–D5.
- **Fuel-cost change** shifts early-game pacing; watch scout ranges in D6.
- **Bot design churn**: cap recipe re-evaluation (e.g. only when a tech level
  changed) so it doesn't burn its 16-design budget on marginal upgrades.
- **Torpedo accuracy as expected value** (no per-shot rolls) flattens
  variance; if battles feel deterministic, switch to per-volley binomial
  sampling from `game.rng` later — contained inside `combat.py`.
- No per-component battle damage (a ship's weapons work at full strength
  until it dies) — accepted simplification, as in the MVP.
