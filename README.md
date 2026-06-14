# Stars! Remake

A modern remake of the classic 1995 4X strategy game *Stars!*, built with a
strict engine/client separation: the headless Python engine serves a web
client, a CLI, and AI opponents through one JSON contract.

## What's playable (MVP)

A full 4X loop: explore with scouts, colonize habitable planets, grow
population, mine minerals, run production queues (mines, factories,
defenses, ships), research tech that unlocks hulls and components, design
your own ships in a Stars!-style slot designer, fight fleet battles (beams
vs torpedoes, shields vs armor), bombard planets, and win by eliminating
everyone else or owning 60% of the galaxy. Turns resolve simultaneously
once every player has submitted orders.

## Architecture

```
packages/engine/   stars-engine  — pure-stdlib game engine (models, turn
                                   processor, fog-of-war scanner, JSON
                                   serializer). No server, no UI.
packages/server/   stars-server  — FastAPI + SQLite multiplayer server.
                                   Thin shell: snapshots, auth tokens,
                                   turn auto-processing, replay history.
packages/bot/      stars-bot     — scripted AI. A pure function from a
                                   player-view dict to an orders dict; it
                                   never imports the engine.
web/               React + TS + Vite client: canvas star map + panels.
```

The contract between everything is the **per-player view document**
(fog-filtered JSON: your planets/fleets, scanned + known planets, designs,
hull/component catalogs, research, events) and the **orders document**
(move / colonize / transfer / production / research / split / merge /
create_design / delete_design). Humans and bots are indistinguishable to
the server.

Determinism: all randomness flows through one seeded RNG on the game state;
same seed + same orders ⇒ identical game. Balance constants live in
`packages/engine/src/stars/engine/rules.py`; the hull and component
catalogs (the ship designer's balance numbers) live in
`packages/engine/src/stars/engine/shipyard.py`.

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/), Node 20+.

```bash
uv sync                  # creates .venv with all packages
cd web && npm install    # web client deps
```

### Play in the browser vs the AI

```bash
# terminal 1 — server (single worker only; in-process turn locks)
uv run uvicorn stars_server.app:app --port 8000

# terminal 2 — web client
cd web && npm run dev    # open http://localhost:5173
```

Create a game with 1 human + N AI opponents in the lobby. Click planets and
fleets to inspect them, queue production, set fleet destinations, then
**Submit turn** — the AI submits instantly and the turn resolves.

### Watch bots fight (no UI)

```bash
uv run python -m stars_bot.selfplay --turns 150 --seed 42
```

### Play hotseat from the CLI (file-based, no server)

```bash
uv run stars new-game --players Alice,Bob --size small --output game.json
uv run stars show-state --game game.json --player 1
uv run stars create-orders --game game.json --player 1   # then edit the JSON
uv run stars process-turn --game game.json
```

### Run an external bot against a server

```bash
uv run python -m stars_bot.http_runner --server http://localhost:8000 \
    --game <game_id> --token <player_token>
```

## Tests

```bash
uv run pytest            # engine + server + bot (~120 tests)
cd web && npm run build  # tsc --noEmit + vite build
```

Notable suites: turn-loop determinism, full build→load→fly→colonize flow,
scripted war to elimination, fog-of-war correctness over the API,
serializer↔Pydantic contract test, 100-turn bot self-play, and two HTTP
bots playing each other through the REST API.

## API sketch

```
POST /api/games                     create (players: humans + AIs) → token
GET  /api/games                     lobby list
POST /api/games/{id}/join           claim a human slot → token
GET  /api/games/{id}                status, turn, who has submitted
GET  /api/games/{id}/view           your fog-filtered view   (Bearer token)
PUT  /api/games/{id}/orders         replace your staged orders
POST /api/games/{id}/preview-design compile+validate a design (live stats)
POST /api/games/{id}/force-turn     creator: process with what's there
GET  /api/games/{id}/turns/{n}/view replay any past turn
```

Regenerate web types after API changes:
`uv run python -c "from stars_server.app import app; import json; open('openapi.json','w').write(json.dumps(app.openapi()))"`
then `cd web && npm run gen:api`.

## The ship designer

Six fixed hulls (Scout → Cruiser) carry typed slots (engine / weapon /
defense / electronics / mechanical / general); you fill them from a
~25-component catalog gated by research. Designs compile down to aggregate
stats — combat, movement, and scanning never look at individual parts.
Rules: every engine slot must be filled, the Colony hull needs a
Colonization Module, designs are immutable once created (delete only while
unused), 16 designs per player. Everyone starts with the shared
"Pathfinder" scout; designs are created/deleted through the normal orders
document, so a new design becomes buildable the turn after you submit it.

Combat is beams vs torpedoes: torpedoes alone fire during the opening
standoff round(s) and half of their damage pierces shields straight into
armor, but they pay an accuracy roll (best torpedo base + your best Battle
Computer − the defender's best Jammer). Beams join after the standoff,
hit reliably, and grind shields first. Shields fully regenerate between
battles; armor damage persists. Fleet fuel use scales with the worst
engine's warp efficiency in the fleet.

Fog of war for designs ("battle-scan"): a scanned enemy fleet reveals its
designs' names and hull types only; full stats appear after you have met
that design in combat.

## Design notes & deliberate MVP simplifications

- Everyone is hostile; no diplomacy. Battles: up to 16 simultaneous rounds,
  weakest ships die first, the armed winner destroys unarmed survivors,
  no fleeing.
- Torpedo accuracy applies as an expected-value multiplier, not per-shot
  rolls; components don't take individual battle damage.
- Colonize/transfer are immediate orders (fleet must already be there)
  rather than Stars! waypoint tasks.
- Fleets refuel for free in orbit of friendly planets.
- Out-of-range explored planets show static survey data only.

Post-MVP candidates: waypoint task queues, diplomacy, minefields/stargates/
mass drivers, native client, LLM-driven opponents.
