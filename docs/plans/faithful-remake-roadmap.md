# Faithful Stars! Remake — Completion Roadmap

Status as of 2026-08-01: **M0–M8 done** — the roadmap is complete
(commits `55724bd`, `6dec86a`, `8c2572f`, `380517b`, `64b6247`, `41b65a5`,
`9fd35d6`, `0f750f3`; M8 hash pinned in a follow-up commit).
Next: the **Stretch** list.

## Context

The project set out to remake the 1995 4X game *Stars!* with a strict
engine/client separation. The MVP (engine, FastAPI server, scripted bot,
React client) plus post-MVP features (ship designer, multi-waypoint
movement, minefields, stargates) were complete; the user then chose the
**faithful remake** direction: close the fidelity gaps with the original
rather than polishing the simplified mechanics as final.

Ordering principle: the six research fields and the race model are the two
roots of the dependency tree — nearly every fidelity feature gates on a new
tech field or a race trait. Movement (warp²/fuel) is independent of both.
Starbases come before combat fidelity (they fight in orbit); planetary
warfare after both.

## Milestones

### ✅ M0 — Hygiene & contract hardening
- Fixed `execute_move_order` dropping waypoint tasks (real bug: clients'
  colonize/transfer-on-arrival never fired); regression tests at engine and
  server layers.
- Creator-token auth on `DELETE /api/games/{id}`; `schema_version` in
  `game_to_dict`; web staged-order rehydration on reload; split/merge fleet
  UI; battle-report section; lobby session archive (resume/delete after
  leaving).

### ✅ M1 — Energy & Biotechnology research fields
- `RESEARCH_FIELDS` grew to the original six; old saves backfill at 0.
  No catalog regating yet — energy/bio-gated components arrive with their
  host features.

### ✅ M2 — Race model, habitability bands, race wizard
- `Race`: per-axis hab bands (low/ideal/high) + immunities, growth, economy
  settings, per-field research cost multipliers, PRT/LRT storage. Defaults
  reproduce pre-wizard behavior exactly.
- Habitability: negative hab (to −45) outside bands; hostile worlds kill
  faster the worse they are.
- `engine/racewizard.py`: point budget + pricing (the wizard's own
  rules.py). Implemented traits: JOAT, IFE (−15% fuel, +1 propulsion).
- Race docs on game create/join, `POST /api/preview-race`, web
  `RaceWizard.tsx`, AI preset races in `stars_bot/races.py`.

### ✅ M3 — True movement: warp², fuel model, logistics
- Warp² LY/turn with continuation through taskless waypoints; task
  waypoints end the turn; fuel exhaustion drifts and strands with an event.
- Per-engine fuel-usage curves × ship mass (hull + components + cargo kT)
  ÷ `FUEL_COST_DIVISOR`; Fuel Mizer ramscoop free ≤ warp 4.
- Per-LY compounding minefield strikes; `fleet_transfer` order (fuel/cargo
  between co-located fleets); route ETAs in the web; fuel-aware bot warps.

### ✅ M4 — Starbases, dock-gated production, repair
- Starbase hulls (Orbital Fort / Space Dock / Space Station) as designer
  hulls flagged `is_starbase`; `Planet.starbase` is a single `Ship`;
  homeworlds start with the shared "Stardock".
- `starbase` production item builds/upgrades (delta pricing); ships require
  a dock (`Hull.dock_capacity`: 0 / mass cap / unlimited).
- Starbases fight in orbital battles and block bombardment until they fall.
- Repair phase before combat: space 2% / planet 5% / dock 20% of armor per
  turn; starbase self-repair 10%; moving fleets don't heal.

### ✅ M5 — Combat fidelity: tokens, initiative, battle plans, relations
- Design-token combat (per-fleet-per-design tokens, damage weakest-first
  within a token), per-design initiative (hull base + Battle Computer +1)
  with immediate damage in firing order.
- Weapon range classes generalize the standoff: battles open at
  `BATTLE_START_RANGE` (3) and close 1/round; batteries (compiled
  per-(kind, range) on the design) fire once the range reaches their
  class — torpedoes 3, Heavy Blaster 2, other beams 1. Torpedo accuracy
  duels are now per-battery (base + firer computer − target jammer).
- Per-fleet battle plans (`SetBattlePlanOrder`: tactic attack/disengage +
  target priority any/armed/unarmed/starbase); disengaging fleets withhold
  fire and escape after `DISENGAGE_ROUNDS`. The armed-winner-kills-unarmed
  rule is gone (targeting handles it).
- Player relations (`SetRelationOrder`, friend/neutral/enemy, missing =
  enemy): battles need an enemy stance on either side, bombardment needs
  the attacker's, friends' minefields are safe, friends' stargates usable.
- Structured `BattleRecord` log (tokens + per-round fire/flee actions) in
  saves and the player view; view also carries a `players` roster +
  resolved `relations`. Web: battle-plan editor in FleetPanel, relations
  panel, round-by-round battle viewer. Bot: warships attack, unarmed
  fleets disengage; selfplay seed re-pinned 15 → 22.

### ✅ M6 — Planetary warfare: bombs, invasion, defenses, terraforming
- Bomb components (kill% / min kill / installations / smart) in a new
  `bomb` slot that only bomber hulls carry; `engine/planetary.py` owns
  bombing and `combat.process_bombardment` is gone — **guns no longer
  hurt planets**, only bombs do.
- Coverage-based defenses: tech-gated `DEFENSE_TYPES` (SDI → Missile
  Battery → Laser Battery → Planetary Shield on energy), coverage
  `1 - (1 - unit)^defenses` capped at `MAX_DEFENSES`; smart bombs face
  halved coverage. The view exposes `defense_coverage` for own planets.
- Ground invasion via `InvadeOrder` / `invade` waypoint task: defenses
  thin the drop, survivors trade at `GROUND_DEFENSE_RATIO`, capture keeps
  half the mines/factories and razes defenses. Starbases block invasion;
  bombing and invading both require an enemy stance (M5 relations).
- Terraforming production items per axis, limited to
  `min(bio, paired field) * 2` clicks from the planet's original value
  (`Planet.original_*`), paired gravity↔propulsion / temperature↔energy /
  radiation↔weapons; Total Terraforming LRT adds clicks and cuts cost.
  Impossible queue items are skipped with an event instead of stalling.
- Bot: designs/builds bombers and sends them at enemy planets, terraforms
  toward its ideal, and now follows `RESEARCH_LADDER` instead of pouring
  everything into weapons (without it, the bot could never reach the
  Bomber hull or biotechnology). Selfplay seed re-pinned 22 → 8.

### ✅ M7 — Logistics & intel
- Remote mining: Mini-Miner/Miner hulls + Robo-Miner components + a
  `remote_mine` toggle **and waypoint task** (fly-and-dig in one order —
  the mining phase runs after waypoint tasks, so robots work on arrival);
  parked robots dig **uninhabited** worlds' ore onto the surface for
  freighter pickup, depleting concentration like colonist mining
  (`engine/mining.py`).
- Intel rework: cloaking (`range * (1 - cloak)`, weakest ship sets a
  fleet's cloak), tachyon detectors (subtract per detecting source), and
  penetrating scanners. The old binary `redact_dynamic` became **three**
  levels — `full` / `surface` / `survey` — so a penetrating scanner has a
  job worth its shorter range: normal range spots a world and its flag,
  penetrating range reads its installations and build queue. A penetrating
  sweep also pierces cloaks outright inside its range (design stats stay
  battle-scan gated).
- Minefield kinds (standard/heavy/speed-trap) with per-kind safe warp,
  damage, radius and decay in `rules.MINE_TYPES`; beam-power sweeping
  before the laying phase; the **SD** PRT lays double and can detonate its
  own standard fields (friendly fire included).
- Ship scrapping with mineral recovery (better at a starbase).
- Catalog expansion: miner/Privateer hulls, mining robots, cloaks, tachyon
  detector, Snooper, heavy/speed-trap dispensers, late-tech
  engine/weapons/armor/shields.
- Bot: reads each field's `safe_warp` off the view instead of one global
  `MINE_SAFE_WARP`.

### ✅ M8 — Endgame & exotics
- Configurable victory conditions at game creation: a `VictoryConditions`
  table (planet share / tech in N fields / score / exceed second place /
  capital ships) with `conditions_needed` and a `min_turns` grace period.
  Defaults reproduce the old 60%-of-planets rule; last survivor always
  wins regardless. `combat.check_victory` moved to `engine/scoring.py`.
- Public score graph: per-turn scores for **every** player in every
  player's view (`score_history`), which is also what makes the
  exceed-second-place condition playable. Web renders a sparkline + table.
- Mass drivers + mineral packets, completing **PP**: catch the load if
  your driver matches the speed, else it lands as a meteor strike
  (colonists and defenses lost, part of the cargo salvaged).
- Wormholes: unowned linked pairs generated with the map; moving onto a
  mouth flings a fleet out of its partner. Mouths stay clear of planets
  (an in-orbit mouth would eat every arriving fleet) and unstable ones
  drift.
- Random events (comet strikes, mineral discoveries) and the Mystery
  Trader, which sells a tech level in the buyer's weakest field — all
  rng-driven and therefore replay-identical.

### Stretch
- 10×10 tactical board + battle VCR consuming M5's battle log; LLM-driven
  opponents (the bot contract was designed for this).

## Cross-cutting gates (every milestone)

Defaults on every new model field so old saves load; serializer both ways +
roundtrip test; `schemas.py` mirror + `npm run gen:api` regen committed; all
randomness via `game.rng` (determinism suite green); balance numbers only in
`rules.py` (hull/component stats in shipyard catalogs, wizard pricing in
racewizard.py); bot updated in the same change whenever a milestone changes
what competent play requires, verified by the seed-pinned selfplay finish
test (re-pin after engine changes alter trajectories) plus a short soak.

## Verification

- `uv run pytest` (all suites) + `uv run ruff check .` after each milestone.
- `uv run python -m stars_bot.selfplay --turns 150 --seed <pinned>` must
  still finish (seed 15 as of M4).
- `cd web && npm run build` as the web gate; regenerate `openapi.json` + TS
  types after any schema change.
