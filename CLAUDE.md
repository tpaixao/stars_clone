# CLAUDE.md

A modern remake of the 1995 4X game *Stars!*. Headless Python engine, FastAPI
multiplayer server, scripted AI bot, and a React web client — strictly
separated so any client (web, CLI, AI) plays through the same JSON contract.

## Layout (uv workspace monorepo)

```
packages/engine/src/stars/    stars-engine: pure-stdlib dataclasses, no deps
  models/        Planet, Fleet/Ship/ShipDesign, Player/Race, design.py
                 (Hull/Component + slot types), battle.py (plans + log),
                 orders, events
  engine/        turn.py (9-phase TurnProcessor), economy.py, combat.py,
                 planetary.py (defenses/bombing/invasion),
                 mining.py (remote mining, scrapping),
                 packets.py (mass drivers), wormholes.py,
                 events.py (random events + Mystery Trader),
                 scoring.py (public score + victory conditions),
                 minefields.py (kinds/laying/sweeping/decay/strikes),
                 research.py, habitability.py, scanner.py (fog of war),
                 shipyard.py (hull/component catalogs, compile_design,
                 validate_design), racewizard.py (race point budget,
                 trait catalog, validate_race), generator.py,
                 rules.py    <- ALL balance constants live here, only here
                 (exceptions: hull/component stats live in shipyard.py's
                 catalogs, race-wizard pricing in racewizard.py — each
                 module is its own rules.py)
  io/serializer.py            <- THE contract: dict<->model for everything,
                 incl. turn_result_to_dict() = the fog-filtered player view
  cli/main.py    file-based hotseat CLI (doubles as the text client)
packages/server/src/stars_server/   FastAPI + SQLite
  app.py, service.py (per-game locks, turn auto-processing, AI hook),
  repository.py (the ONLY module with SQL), db.py, schemas.py (Pydantic)
packages/bot/src/stars_bot/   bot.py = pure view-dict -> orders-dict function
                              (never imports the engine), selfplay.py,
                              http_runner.py
web/                          React 19 + TS + Vite (NOT in the uv workspace)
  src/designer/  ShipDesigner.tsx full-screen overlay (opened from TurnBar)
  src/battle/    the battle VCR: replay.ts (record -> frames, pure) +
                 BattleVCR.tsx (overlay, opened from MessagesPanel)
  src/mobile/    the phone shell: useIsMobile.ts (breakpoint hooks),
                 BottomSheet.tsx, MobileTabBar.tsx, MobileGameShell.tsx
  src/mobile.css ALL responsive overrides live here, only here
```

## Commands

```bash
uv sync                                   # all python packages -> .venv
uv run pytest                             # all suites (~180 tests, ~40s)
uv run pytest packages/engine/tests -q    # engine only (fast)
uv run ruff check .
uv run python -m stars_bot.selfplay --turns 150 --seed 42   # watch bots play

uv run uvicorn stars_server.app:app --port 8000   # server (SINGLE worker only)
cd web && npm run dev                             # client on :5173, proxies /api
cd web && npm run build                           # gate: tsc --noEmit + vite build
```

After changing API schemas, regenerate the committed TS types:

```bash
uv run python -c "from stars_server.app import app; import json; open('openapi.json','w').write(json.dumps(app.openapi(), indent=1))"
cd web && npm run gen:api
```

## Architecture invariants (do not break)

1. **The JSON view/orders documents are the contract.** Every client — web,
   CLI, bot — consumes `turn_result_to_dict()` output and produces a
   `PlayerOrders` document. The bot must stay engine-import-free.
2. **Engine = dataclasses, zero deps.** Pydantic exists only in
   `stars_server/schemas.py`, which mirrors the serializer's dict shapes.
   `packages/server/tests/test_contract.py` fails if they drift.
3. **Determinism.** All turn-processing randomness comes from `game.rng`
   (seeded, serialized via `getstate()`). Same seed + same orders must give
   an identical `game_to_dict()` — `test_determinism.py` and the bot
   self-play determinism test enforce it. Never call the `random` module
   directly in engine code.
4. **Balance numbers go in `engine/rules.py`**, never inline in logic.
5. **Server runs one process/worker** — turn processing relies on in-process
   per-game `threading.Lock`s. SQLite in WAL mode, snapshot of full state
   per turn (`game_states` table) gives free replay.
6. Fog of war: redact what an out-of-range player shouldn't know. Planets
   come at three intel levels via `planet_view(..., detail=...)` in
   serializer.py — `full`, `surface`, `survey` (see "Logistics & intel").

## Adding a game mechanic (the standard ripple)

1. Model fields in `packages/engine/src/stars/models/*` (+ defaults so old
   saves load).
2. Logic in a focused `engine/` module; constants in `rules.py`; wire into
   `TurnProcessor.process_full_turn` (phase order is documented in its
   docstring). New player actions = new order dataclass in `models/orders.py`
   + validate/execute pair registered in `TurnProcessor._handlers`.
3. Serializer: extend `x_to_dict`/`dict_to_x` both ways (roundtrip test
   catches misses), and the view in `turn_result_to_dict` if clients need it.
4. Mirror new view/order fields in `stars_server/schemas.py`, regenerate web
   types (commands above).
5. Tests per layer; emit `GameEvent`s for anything a player should hear about.

## Gotchas

- Test dirs have no `__init__.py`; pytest runs with `--import-mode=importlib`
  (multiple `tests/` roots share module names). Don't add `__init__.py` there.
- `GameState.rng` is `compare=False`; `create_new_game(seed=None)` draws a
  real seed and stores it.
- `games.current_turn` in the DB = the turn players are submitting orders
  for; `game_states[turn]`/`turn_results[turn]` are the state/view at the
  START of that turn. Processing turn N writes snapshot+views for N+1.
- Orders are validated twice: at PUT (reject with 422 + reasons) and at
  execution (failures land in `order_results`).
- An AI player must never wedge a game: `service._run_ai_players` falls back
  to empty orders on any bot/validation error.
- Population is absolute colonists (not thousands). 1 kT cargo = 100
  colonists. Fleets refuel free in orbit of friendly planets.
- The bot can't import the engine, so it mirrors a few contract constants in
  `bot.py` (`DESIGN_CAP = 16`, `COLONISTS_PER_KT = 100`, `MINE_SAFE_WARP = 4`,
  `STARGATE_RANGE = 150`, `FUEL_COST_DIVISOR = 25000`,
  `IFE_FUEL_FACTOR = 0.85`, `TERRAFORM_PAIRED`) — keep them in sync
  with `rules.py` if those ever change. (The web client mirrors
  `STARGATE_RANGE` in `FleetPanel.tsx` and `TERRAFORM_PAIRED` in
  `PlanetPanel.tsx` too.) Minefield safe warps are NOT mirrored: each
  field's `safe_warp` rides in the view, since it varies by kind.
- The bot's research follows `RESEARCH_LADDER` in `bot.py`: colonization
  first, then a fixed climb so later-milestone tech (bombs, the Bomber
  hull, terraforming) is actually reachable. Extend it when a milestone
  gates a feature behind new tech, or the bot will never use that feature.
- Designs are created during turn processing: a `create_design` staged this
  turn is buildable only next turn (the web designer shows it as PENDING).
- Bot self-play finishing a game within 150 turns is seed-dependent (most
  seeds stall around the 60% planet threshold); `test_finishes_a_game` pins
  a seed that does finish (currently 8). Don't expect arbitrary seeds to,
  and re-pin after engine changes that alter game trajectories.
- Windows checkout: ignore the LF/CRLF git warnings.

## Ship designer (post-MVP milestone, implemented)

- Players compile designs from fixed hulls + typed slots (engine/weapon/
  defense/electronics/mechanical/general; general = any non-engine) via
  `CreateDesignOrder`; `shipyard.compile_design` reduces a recipe to the
  aggregate stats on `ShipDesign`, so combat/economy/movement/scanner never
  see components. Designs are immutable, capped at 16/player, deletable
  only while unused; `owner_id=None` marks the shared starter "Pathfinder".
- Combat is the M5 token model (see "Combat & relations" below). Torpedoes
  pierce shields with `TORPEDO_PIERCE_FRACTION` of their damage and duel
  accuracy per battery (base + firer's Battle Computer − target's Jammer,
  clamped). Beams grind shields first. `ship.damage` is armor-only; shields
  regenerate every battle. Bombardment uses beam+torpedo attack with no
  accuracy/shield logic.
- Design fog of war ("battle-scan"): scanned enemy fleets reveal design
  name + hull only; `Player.known_enemy_designs` (populated by combat)
  unlocks full stats. Own + shared designs are always fully visible.
- The view carries the full `hulls` and `components` catalogs, each entry
  with an `available` flag (tech met) — clients and the bot build designer
  UIs/recipes from these instead of hardcoding the catalogs.
- Movement is `warp²` LY/turn (original Stars! speeds). A fleet passes
  through taskless waypoints with turn-time to spare; a task waypoint ends
  its turn. Fuel per ship = `distance * engine usage[warp] * (design mass +
  cargo kT) / FUEL_COST_DIVISOR`; per-warp usage curves live on engine
  components in shipyard.py (zero entries = ramscoop-free travel, e.g. the
  Fuel Mizer ≤ warp 4). Running dry drifts the fleet as far as its tanks
  allow, clears the route, and emits a `fuel_exhausted` event.
- `POST /api/games/{id}/preview-design` compiles/validates a prospective
  design server-side; the web designer renders its output verbatim (never
  re-implement compile math client-side).
- The legacy `attack`/`hit_points` design fields are derived properties
  (beam+torpedo, armor+shields) kept for old saves; the serializer reads
  them as fallbacks but no longer emits them in views.

## Races (implemented)

- `Race` carries per-axis habitability bands (low/ideal/high) + immunities,
  growth rate, economy settings (colonists per resource/factory/mine,
  factory/mine output), per-field research cost multipliers, and `prt`/`lrts`
  trait storage. **Every default reproduces pre-wizard behavior**, so old
  saves and default players are unchanged; `dict_to_race` backfills.
- Habitability: comfort falls linearly from the ideal to the band edge
  (geometric mean across axes); outside any band the planet is **negative**
  (to −45, ≥1 click = at least −1) and colonists die faster the worse it is.
- `engine/racewizard.py` prices deviations from the default template against
  `POINT_BUDGET`; only implemented traits are selectable (PRTs: JOAT,
  SD = Space Demolition, PP = Packet Physics; LRTs: IFE = −15% fuel + starting propulsion 1,
  TT = Total Terraforming). Trait behaviors land with their host features —
  keep `PRTS`/`LRTS` in sync as milestones add them.
- Race documents ride `POST /api/games` player slots and `/join`;
  `POST /api/preview-race` (unauthenticated, pure) validates and prices —
  the web `RaceWizard.tsx` renders its output verbatim. AI slots without a
  race get presets from `stars_bot/races.py` (plain dicts; a server test
  pins them wizard-valid). Joining with a race rewrites the lobby-state
  player + homeworld env + starting tech and refreshes stored views.

## Starbases (implemented)

- Starbase hulls (Orbital Fort, Space Dock, Space Station) are regular
  designer hulls flagged `is_starbase`; a planet holds at most one starbase
  as `Planet.starbase` (a single `Ship`, so combat damage sticks). Every
  homeworld starts with the shared "Stardock" starter (design id 2).
- The `"starbase"` production item (with `design_id`) builds one; replacing
  an existing starbase is an upgrade priced at the component-wise cost
  delta (resource floor `STARBASE_UPGRADE_MIN_FRACTION`).
- **Ships require a dock**: `Hull.dock_capacity` (0 = none — Orbital Fort,
  -1 = unlimited, else max ship mass). Validation accepts a ship queued
  behind a starbase item in the same queue; production stalls with an event
  if the dock is missing/too small at build time.
- Combat: starbases join orbital battles on their owner's side (ephemeral
  fleet wrapping the actual Ship); a planet cannot be bombarded while its
  starbase stands. Scanned enemy planets reveal the starbase design under
  the battle-scan rule.
- Repair phase (before combat, so last turn's wounds heal first): stationary
  fleets heal `REPAIR_RATE_SPACE/PLANET/DOCK` of design armor per turn;
  starbases heal themselves at `REPAIR_RATE_STARBASE`. Moving fleets don't
  repair.

## Endgame & exotics (M8, implemented)

- **Configurable victory** (`models/victory.py`, `engine/scoring.py`):
  a game carries a `VictoryConditions` table — planet share, tech level in
  N fields, score, exceed-second-place, capital ships — plus
  `conditions_needed` and a `min_turns` grace period. Defaults reproduce
  the pre-M8 rule (own 60% of planets), except that threshold wins now
  wait out `min_turns`; **being the last survivor always wins, grace
  period or not**. Set at creation via `POST /api/games`.
  `combat.check_victory` is gone — `scoring.check_victory` replaces it.
- **Public scoring**: every player's score, and its components, is
  computed each turn into `GameState.score_history` and shipped to
  *everyone* in the view. That openness is what makes the
  exceed-second-place condition playable, and it drives the web score
  graph. Weights live in `rules.SCORE_WEIGHTS`.
- **Mass drivers & packets** (`engine/packets.py`): the `mass_driver`
  production item lets a planet hurl surface minerals at another world at
  `MASS_DRIVER_WARP`. A target whose own driver matches the speed (and
  whose owner is friendly) **catches** the load intact; otherwise the
  packet cracks the planet — colonists die and defenses shatter in
  proportion to mass × unmatched speed, and only
  `PACKET_IMPACT_RECOVERY` is salvaged. Uninhabited worlds just collect
  the debris. The **PP** trait throws `PP_DRIVER_BONUS_WARP` faster than
  anyone without it can catch.
- **Wormholes** (`engine/wormholes.py`): unowned linked pairs generated
  with the map. A fleet that *moves* onto a mouth is flung out of its
  partner and loses its route. Mouths are kept
  `WORMHOLE_MIN_PLANET_DISTANCE` clear of every planet — a mouth in orbit
  would swallow every fleet that ever arrived there — and unstable ones
  drift, refusing any step that would break that clearance.
- **Random events & the Mystery Trader** (`engine/events.py`): comet
  strikes (enrich the crust, kill colonists) and mineral discoveries roll
  each turn; a trader wanders the map and trades a tech level in the
  buyer's *weakest* field for `TRADER_PRICE` kT. All of it runs off
  `game.rng`, so replays stay identical.

## Logistics & intel (M7, implemented)

- **Three intel levels** on planets, carried in the view as `detail`:
  `full` (own planets, or a **penetrating scanner** in range), `surface`
  (scanned normally — owner, population, starbase, but installations /
  stockpiles / build queue hidden), `survey` (remembered, out of range —
  static environment only). Penetrating range is *shorter* than normal
  range, so you spot worlds far out and read them close in.
- **Cloaking**: `Component.cloak` shrinks the range at which enemies
  detect a fleet (`range * (1 - cloak)`). A fleet's cloak is its
  **weakest** ship's, so one bare hull exposes the group. Counters:
  the **Tachyon Detector** subtracts from the cloak per detecting source,
  and a **penetrating sweep pierces cloaks outright** inside its range.
  Design stats stay battle-scan-gated regardless of how a fleet was seen.
- **Minefield kinds** (`Minefield.kind`, per-kind table in
  `rules.MINE_TYPES`): standard (the pre-M7 numbers exactly, so old saves
  are unchanged), heavy (smaller cloud, far more damage), speed trap
  (safe warp 2, barely scratches). A design lays the kind of its heaviest
  dispenser; the view carries each field's `kind` + `safe_warp` so
  clients/bot never duplicate the table.
- **Mine sweeping**: stationary fleets clear `beam attack *
  MINE_SWEEP_PER_BEAM` mines/turn from hostile fields they sit in — beams
  only, and before the laying phase so a fleet cannot sweep mines dropped
  after it arrived.
- **Space Demolition PRT**: lays at `SD_MINE_LAYING_FACTOR` and may fire
  `DetonateMinefieldsOrder`, blowing every standard field it owns for
  `DETONATION_DAMAGE` to *every* fleet inside — its own included.
- **Remote mining** (`engine/mining.py`): a parked fleet with mining
  robots and `remote_mining` on digs an **uninhabited** planet's ore onto
  its surface for a freighter to collect, depleting concentration exactly
  as colonist mining does. It refuses inhabited worlds (and says so with a
  `mining_idle` event). Switch it on with `RemoteMineOrder` or, to fly and
  dig in one order, a `remote_mine` waypoint task — the mining phase runs
  after waypoint tasks, so robots work the turn they land.
- **Scrapping**: `ScrapFleetOrder` at an owned planet returns
  `SCRAP_RECOVERY` of the hulls' mineral cost (`SCRAP_RECOVERY_STARBASE`
  with a dock), lands any cargo, and disbands the fleet.
- Catalog grew toward the original list: Mini-Miner/Miner/Privateer hulls,
  mining robots, cloaks, tachyon detector, Snooper (penetrating), heavy +
  speed-trap dispensers, and late-tech engine/weapon/armor/shield entries.

## Planetary warfare (M6, implemented)

- **Bombs, not guns**: only `bomb`-slot components hurt planets, and they
  fit only bomb-bay hulls (the Bomber). `engine/planetary.py` owns
  bombing/invasion; `combat.process_bombardment` is gone. Bombing runs
  each turn a bomber orbits an enemy planet with no starbase and no armed
  garrison: kills `max(pop * kill%, min_kill) * (1 - coverage)` plus a
  smart-bomb channel at halved coverage, and destroys
  `installations * (1 - coverage)` (defenses first, then mines/factories).
- **Coverage defenses**: `rules.DEFENSE_TYPES` is tech-gated (SDI →
  Missile Battery → Laser Battery → Planetary Shield on energy); a planet
  uses the best type its owner's tech allows and coverage compounds as
  `1 - (1 - unit)^defenses`, capped at `MAX_DEFENSES`. The view exposes
  `defense_coverage` for the viewer's own planets only (it would leak the
  owner's energy tech otherwise).
- **Ground invasion**: `InvadeOrder` (or an `invade` waypoint task) drops
  colonists. Defenses kill `coverage * INVASION_DEFENSE_FACTOR` of the
  drop, survivors trade against `pop * GROUND_DEFENSE_RATIO`, and a
  capture keeps `INVASION_INSTALLATION_SURVIVAL` of mines/factories with
  defenses razed. A starbase blocks invasion outright; you must be at war
  (relations) to invade or bomb.
- **Terraforming**: `terraform_gravity/temperature/radiation` production
  items move one axis 1 click toward the owner's race ideal. Total clicks
  per axis are capped at `min(biotechnology, paired field) *
  TERRAFORM_CLICKS_PER_TECH` from the planet's *original* value
  (`Planet.original_*`, snapshotted on the first click), paired
  gravity↔propulsion / temperature↔energy / radiation↔weapons. The
  Total Terraforming LRT adds flat clicks and cuts the cost. Items that
  can never complete (past the limit/ideal, or defenses at the cap) are
  dropped from the queue with a `production_skipped` event rather than
  stalling it.

## Combat & relations (M5, implemented)

- **Design tokens**: a battle groups each fleet's ships by design into
  tokens; damage pours into a token's ships weakest-first. Tokens fire in
  **initiative** order (design initiative = hull base + components, e.g.
  Battle Computer +1) and damage applies immediately — high-initiative
  ships can silence return fire.
- **Range classes**: battles open at `BATTLE_START_RANGE` and close 1
  range per round; a weapon battery (`ShipDesign.weapons`, compiled per
  (kind, range)) fires only once the range reaches its class. Range-3
  torpedoes own the opening rounds vs range-1 beams (the old standoff,
  generalized); the Heavy Blaster is a range-2 beam. Legacy designs
  without a weapons list backfill via `ShipDesign.batteries()`.
- **Battle plans**: `Fleet.battle_plan` (tactic + primary_target) set via
  `SetBattlePlanOrder`, persists on the fleet. "disengage" withholds fire
  and escapes the battle at the end of round `DISENGAGE_ROUNDS`;
  target priority (armed/unarmed/starbase/any) picks what to shoot first.
  The bot keeps warships on attack and puts unarmed fleets on disengage.
- **Relations**: `Player.relations` (friend/neutral/enemy per player;
  missing = enemy, so old saves stay everyone-hostile) set via
  `SetRelationOrder`. A battle happens when EITHER side calls the other an
  enemy; bombing/invading requires the attacker to call the planet owner an
  enemy; a friend's minefields are safe and their stargates usable.
- **Battle log**: every battle appends a `BattleRecord` (tokens +
  per-round fire/flee actions) to `game.battles`, serialized in saves and
  delivered in the view (`battles`, filtered to participants). The web
  MessagesPanel renders it round-by-round and hands it to the VCR (see
  "Battle VCR"). The view also carries a public `players` roster and the
  viewer's resolved `relations`.

## Battle VCR (implemented)

- `web/src/battle/` is **pure UI over the record** — the client never
  re-derives combat. `replay.ts` walks a `BattleView` once into frames
  (frame 0 = deployment, then one per round opening and one per action),
  carrying each token's ships/damage/fled plus per-frame firing/hit/kill
  flags; `BattleVCR.tsx` draws a frame and runs the transport.
- Ship counts come from subtracting each action's `ships_destroyed`, and
  hp bars from `armor`/`shields` × `count_start` on the design (combat
  battle-scans every participating design, so the view has full stats).
  `actionText()` is shared with the MessagesPanel log so the two never
  drift in wording.
- The stage is a schematic of the M5 model, not a starfield: the viewer's
  tokens left, everyone else's right, the two columns closing as
  `round.range` drops. Battles ride only this turn's view, so
  `replayBattleId` in the store is cleared on `new_turn`.

## Mobile web client (implemented)

- **Desktop is the baseline and must not shift.** `styles.css` stays
  desktop-only; every responsive rule lives in `mobile.css` inside
  `@media (max-width: 820px)` or `@media (pointer: coarse)`. The 820px
  breakpoint is mirrored in `mobile/useIsMobile.ts` (`useIsMobile`,
  `useCoarsePointer`) — keep the two in sync.
- **Phone shell**: `GameScreen` picks `MobileGameShell` (full-bleed map +
  draggable `BottomSheet` + `MobileTabBar`) over the desktop map+sidebar. The
  panel components are reused verbatim in both; only the container differs.
  Sheet snaps are peek/half/full, and `HALF_HIDDEN`/`PEEK_VISIBLE_PX` in
  `BottomSheet.tsx` must match the `.sheet-half`/`.sheet-peek` transforms.
  Selecting on the map opens the Selection tab; targeting a route or
  recentering on an event drops the sheet to peek so the map is clear.
- **Map input is pointer events**, one path for mouse/touch/pen: drag = pan,
  two fingers = pinch-zoom + pan, tap = select (repeat taps cycle
  planet → fleet), double-tap = zoom in. The canvas is `touch-action: none`
  and DPR-scaled — `sizeRef` holds the CSS-pixel size and every other
  coordinate in `StarMapCanvas.tsx` is CSS pixels. Sizing happens in a
  `useLayoutEffect` as well as the `ResizeObserver`, since the observer's
  first callback is async.
- **No keyboard on a phone**: waypoint targeting is exited with the *Done*
  button in `MapControls.tsx`; the `Escape` handler stays for desktop.
- Tap targets are gated on `(pointer: coarse)`, not width, so touch laptops
  get them too; inputs go to 16px there to stop iOS zooming on focus.

## Deliberate MVP simplifications (documented, fine to revisit on request)

Fleets follow a multi-waypoint route (`Fleet.waypoints`, warp² LY/turn with
continuation through taskless waypoints, per-leg warp). A waypoint may carry
an on-arrival `WaypointTask` (colonize/transfer/invade/remote_mine) —
executed in `TurnProcessor.process_waypoint_tasks` after movement, before
combat, by replaying the matching order handler; the standalone immediate
orders still work too. A `MoveOrder` always replaces the *whole* route, so a
client amending an underway fleet re-sends the remaining waypoints plus its
edits (`fleetRoute()` in the web store seeds the editor from `fleet.waypoints`
when nothing is staged yet); an **empty waypoint list is a legal move order**
meaning "cancel the route and hold position". Combat: torpedo accuracy is
an expected-value multiplier (no per-shot rolls); no per-component battle
damage; disengaging tokens withhold fire while fleeing; no 10×10 tactical
board yet, so the VCR replays the log on a two-column range schematic
rather than on a board. Planetary warfare: bombing is a
single aggregate run per turn (no per-bomb sequencing), invasion resolves in
one shot with no multi-turn siege, and terraforming has no
"deterraforming" of enemy worlds. Minefields (see "Logistics & intel")
simplify as: a strike halts a fleet's future route yet it keeps the
position reached that turn, sweeping clears a flat beam-derived count with
one field per fleet per turn, and detonation is all-or-nothing across a
player's standard fields. Remote mining has no bot logistics chain (the
scripted bot never builds miners — a player/LLM opponent can). Stargates
exist too (a `"stargate"` production item
builds a planetary gate; `GateJumpOrder` teleports a fleet instantly between
two gated planets within `STARGATE_RANGE`, refueling free on arrival), with
simplifications: each endpoint must be owned by the jumper or a player who
calls the jumper a friend, the range cap is the only limit (no ship-mass
cap / overgating damage), and one gate per planet. Relations are one-sided
stances (no treaty negotiation UI beyond the stance selector). Post-MVP
wishlist: LLM-driven opponents (the bot contract was designed for this).
