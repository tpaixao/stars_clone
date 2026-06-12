# CLAUDE.md

A modern remake of the 1995 4X game *Stars!*. Headless Python engine, FastAPI
multiplayer server, scripted AI bot, and a React web client — strictly
separated so any client (web, CLI, AI) plays through the same JSON contract.

## Layout (uv workspace monorepo)

```
packages/engine/src/stars/    stars-engine: pure-stdlib dataclasses, no deps
  models/        Planet, Fleet/Ship/ShipDesign, Player/Race, orders, events
  engine/        turn.py (9-phase TurnProcessor), economy.py, combat.py,
                 research.py, habitability.py, scanner.py (fog of war),
                 designs.py (static ship catalog), generator.py,
                 rules.py    <- ALL balance constants live here, only here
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
```

## Commands

```bash
uv sync                                   # all python packages -> .venv
uv run pytest                             # all suites (~125 tests, ~40s)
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
6. Fog of war: redact what an out-of-range player shouldn't know. Known but
   not-currently-scanned planets get dynamic fields zeroed in the view
   (see `planet_view(..., redact_dynamic=True)` in serializer.py).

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
- Windows checkout: ignore the LF/CRLF git warnings.

## Deliberate MVP simplifications (documented, fine to revisit on request)

Static ship catalog gated by tech (no component slots); everyone hostile, no
diplomacy; colonize/transfer are immediate orders, not waypoint tasks;
combat has no fleeing and the armed winner kills unarmed survivors. Post-MVP
wishlist: waypoint queues, diplomacy, custom designs, minefields/stargates,
LLM-driven opponents (the bot contract was designed for this).
