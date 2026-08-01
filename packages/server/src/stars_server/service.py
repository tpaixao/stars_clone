"""Game orchestration: creation, joining, order staging, turn processing.

The engine remains the single source of game rules. This layer loads
snapshots from SQLite, runs the engine, and stores results. Each game has a
process-local lock; order submission and turn processing always run under
it. Run the server as a single process (one uvicorn worker).
"""

from __future__ import annotations

import secrets
import threading
import uuid
from typing import Any, Dict, List, Optional

from stars.engine import racewizard, shipyard
from stars.engine.game import GameState, create_new_game
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor, TurnResult
from stars.io.serializer import Serializer

from . import repository
from .db import connect, init_db


def _ai_preset_races() -> List[Dict[str, Any]]:
    """Preset race documents for AI players (empty if the bot is absent)."""
    try:
        from stars_bot.races import AI_PRESETS
    except Exception:
        return []
    return AI_PRESETS


class ServiceError(Exception):
    """Domain error mapped to an HTTP status by the API layer."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class GameService:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._serializer = Serializer()
        self._locks: Dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        init_db(db_path)

    def _lock(self, game_id: str) -> threading.Lock:
        with self._locks_guard:
            if game_id not in self._locks:
                self._locks[game_id] = threading.Lock()
            return self._locks[game_id]

    # --- lifecycle ---

    def create_game(
        self,
        name: str,
        galaxy_size: str,
        players: List[Dict[str, Any]],
        seed: Optional[int] = None,
        victory_conditions: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Create a game. The creator claims the first human slot.

        `players` is a list of {"name": str, "is_ai": bool}; at least one
        human slot is required.
        """
        if len(players) < 2:
            raise ServiceError("A game needs at least 2 players")
        humans = [p for p in players if not p.get("is_ai")]
        if not humans:
            raise ServiceError("A game needs at least one human player")

        game_id = uuid.uuid4().hex[:12]
        races = []
        ai_presets = _ai_preset_races()
        ai_index = 0
        for spec in players:
            race_doc = spec.get("race")
            if race_doc is None and spec.get("is_ai") and ai_presets:
                race_doc = ai_presets[ai_index % len(ai_presets)]
                ai_index += 1
            races.append(self._checked_race(race_doc))
        game = create_new_game(
            [p["name"] for p in players],
            galaxy_size=galaxy_size,
            seed=seed,
            races=races,
            victory_conditions=(
                self._serializer.dict_to_victory(victory_conditions)
                if victory_conditions
                else None
            ),
        )

        creator_token = secrets.token_urlsafe(16)
        creator_claimed = False

        conn = connect(self.db_path)
        try:
            with conn:
                # Game is active immediately when only one human slot exists
                open_humans = len(humans) - 1
                status = "lobby" if open_humans > 0 else "active"
                repository.create_game(
                    conn,
                    game_id,
                    name,
                    status,
                    num_players=len(players),
                    settings={"galaxy_size": galaxy_size, "seed": game.seed},
                )
                creator_player_id = None
                for engine_player, spec in zip(game.players, players):
                    is_ai = bool(spec.get("is_ai"))
                    token = None
                    is_creator = False
                    if not is_ai and not creator_claimed:
                        token = creator_token
                        is_creator = True
                        creator_claimed = True
                        creator_player_id = engine_player.id
                    repository.add_player(
                        conn,
                        game_id,
                        engine_player.id,
                        engine_player.name,
                        token,
                        is_ai,
                        is_creator,
                    )
                repository.save_state(
                    conn, game_id, game.turn, self._serializer.game_to_dict(game)
                )
                self._store_views(conn, game_id, game, results=None)
        finally:
            conn.close()

        # AI players act as soon as the game starts
        if status == "active":
            self._run_ai_players(game_id)

        return {
            "game_id": game_id,
            "player_id": creator_player_id,
            "token": creator_token,
            "status": status,
        }

    def join_game(
        self,
        game_id: str,
        name: Optional[str] = None,
        race: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        token = secrets.token_urlsafe(16)
        checked_race = self._checked_race(race)
        with self._lock(game_id):
            conn = connect(self.db_path)
            try:
                with conn:
                    row = repository.get_game(conn, game_id)
                    if row is None:
                        raise ServiceError("Game not found", 404)
                    if row["status"] != "lobby":
                        raise ServiceError("Game is not open for joining", 409)
                    claimed = repository.claim_open_slot(conn, game_id, token, name)
                    if claimed is None:
                        raise ServiceError("No open slots", 409)
                    player_id = claimed["player_id"]
                    player_name = claimed["name"]
                    if checked_race is not None:
                        self._apply_race_to_slot(
                            conn, game_id, row["current_turn"], player_id, checked_race
                        )
                    if repository.count_unclaimed_slots(conn, game_id) == 0:
                        repository.set_game_status(conn, game_id, "active")
                        started = True
                    else:
                        started = False
            finally:
                conn.close()

        if started:
            self._run_ai_players(game_id)
        return {"player_id": player_id, "token": token, "name": player_name}

    def _checked_race(self, race_doc: Optional[Dict[str, Any]]):
        """Validate and deserialize a race document (None passes through)."""
        if race_doc is None:
            return None
        race = self._serializer.dict_to_race(race_doc)
        _, errors = racewizard.validate_race(race)
        if errors:
            raise ServiceError("Invalid race: " + "; ".join(errors), 422)
        return race

    def _apply_race_to_slot(
        self, conn, game_id: str, turn: int, player_id: int, race
    ) -> None:
        """Give a just-joined player their custom race in the stored state.

        Only valid while the game is in the lobby: rewrites the player's
        race, re-shapes their homeworld to the race's ideals, applies
        trait-derived starting tech, and refreshes the stored views.
        """
        state_data = repository.load_state(conn, game_id, turn)
        if state_data is None:
            raise ServiceError("Game state missing", 500)
        game = self._serializer.dict_to_game(state_data)
        player = game.get_player(player_id)
        if player is None:
            raise ServiceError("Player missing from game state", 500)
        player.race = race
        for field, level in racewizard.starting_tech(race).items():
            player.tech_levels[field] = max(player.tech_levels.get(field, 0), level)
        home = (
            game.galaxy.get_planet(player.home_world_id)
            if player.home_world_id is not None
            else None
        )
        if home is not None:
            home.gravity = race.ideal_gravity
            home.temperature = race.ideal_temperature
            home.radiation = race.ideal_radiation
        repository.save_state(
            conn, game_id, game.turn, self._serializer.game_to_dict(game)
        )
        self._store_views(conn, game_id, game, results=None)

    def preview_race(self, race_doc: Dict[str, Any]) -> Dict[str, Any]:
        """Validate a prospective race; pure computation, no game needed."""
        race = self._serializer.dict_to_race(race_doc)
        points_remaining, errors = racewizard.validate_race(race)
        return {
            "valid": not errors,
            "points_remaining": points_remaining,
            "errors": errors,
            "point_budget": racewizard.POINT_BUDGET,
        }

    def delete_game(self, game_id: str) -> Dict[str, Any]:
        """Delete a game and all of its stored state.

        Runs under the game's lock so it can't race an in-flight turn. The
        lock is discarded afterwards since the game no longer exists.
        """
        lock = self._lock(game_id)
        with lock:
            conn = connect(self.db_path)
            try:
                with conn:
                    if repository.get_game(conn, game_id) is None:
                        raise ServiceError("Game not found", 404)
                    repository.delete_game(conn, game_id)
            finally:
                conn.close()
        with self._locks_guard:
            self._locks.pop(game_id, None)
        return {"deleted": True, "game_id": game_id}

    # --- queries ---

    def list_games(self) -> List[Dict[str, Any]]:
        conn = connect(self.db_path)
        try:
            games = []
            for row in repository.list_games(conn):
                games.append(
                    {
                        "game_id": row["id"],
                        "name": row["name"],
                        "status": row["status"],
                        "current_turn": row["current_turn"],
                        "num_players": row["num_players"],
                        "open_slots": repository.count_unclaimed_slots(conn, row["id"]),
                    }
                )
            return games
        finally:
            conn.close()

    def get_meta(self, game_id: str) -> Dict[str, Any]:
        conn = connect(self.db_path)
        try:
            row = repository.get_game(conn, game_id)
            if row is None:
                raise ServiceError("Game not found", 404)
            submitted = set(
                repository.get_submitted_player_ids(conn, game_id, row["current_turn"])
            )
            players = [
                {
                    "player_id": p["player_id"],
                    "name": p["name"],
                    "is_ai": bool(p["is_ai"]),
                    "submitted": p["player_id"] in submitted,
                }
                for p in repository.get_players(conn, game_id)
            ]
            return {
                "game_id": row["id"],
                "name": row["name"],
                "status": row["status"],
                "current_turn": row["current_turn"],
                "players": players,
            }
        finally:
            conn.close()

    def authenticate(self, game_id: str, token: str) -> Dict[str, Any]:
        conn = connect(self.db_path)
        try:
            row = repository.get_player_by_token(conn, game_id, token)
            if row is None:
                raise ServiceError("Invalid token", 401)
            return {
                "player_id": row["player_id"],
                "is_creator": bool(row["is_creator"]),
            }
        finally:
            conn.close()

    def get_view(
        self, game_id: str, player_id: int, turn: Optional[int] = None
    ) -> Dict[str, Any]:
        conn = connect(self.db_path)
        try:
            row = repository.get_game(conn, game_id)
            if row is None:
                raise ServiceError("Game not found", 404)
            target_turn = turn if turn is not None else row["current_turn"]
            view = repository.load_turn_result(conn, game_id, target_turn, player_id)
            if view is None:
                raise ServiceError(f"No view for turn {target_turn}", 404)
            staged = repository.get_orders(conn, game_id, target_turn, player_id)
            view["staged_orders"] = staged
            return view
        finally:
            conn.close()

    def get_staged_orders(self, game_id: str, player_id: int) -> Optional[Dict[str, Any]]:
        conn = connect(self.db_path)
        try:
            row = repository.get_game(conn, game_id)
            if row is None:
                raise ServiceError("Game not found", 404)
            return repository.get_orders(conn, game_id, row["current_turn"], player_id)
        finally:
            conn.close()

    def preview_design(
        self,
        game_id: str,
        player_id: int,
        name: str,
        hull_id: int,
        slot_fills: List[Optional[int]],
    ) -> Dict[str, Any]:
        """Compile + validate a prospective design against the player's tech.

        The single source of truth for design math: clients render the
        result verbatim instead of re-implementing compile_design.
        """
        conn = connect(self.db_path)
        try:
            game_row = repository.get_game(conn, game_id)
            if game_row is None:
                raise ServiceError("Game not found", 404)
            state = repository.load_state(conn, game_id, game_row["current_turn"])
            game = self._serializer.dict_to_game(state)
        finally:
            conn.close()

        player = game.get_player(player_id)
        if player is None:
            raise ServiceError("Player not in game", 404)

        errors = shipyard.validate_design(
            player, name, hull_id, slot_fills, game.ship_designs
        )
        stats = None
        hull = shipyard.HULLS.get(hull_id)
        compilable = (
            hull is not None
            and len(slot_fills) == len(hull.slots)
            and all(f is None or f in shipyard.COMPONENTS for f in slot_fills)
        )
        if compilable:
            design = shipyard.compile_design(name or "Preview", hull, slot_fills)
            stats = self._serializer.design_to_dict(design)
        return {"valid": not errors, "errors": errors, "stats": stats}

    # --- order submission & turn processing ---

    def submit_orders(
        self, game_id: str, player_id: int, orders_doc: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate and stage a player's full orders document.

        When every active player has submitted, the turn is processed.
        """
        with self._lock(game_id):
            conn = connect(self.db_path)
            try:
                game_row = repository.get_game(conn, game_id)
                if game_row is None:
                    raise ServiceError("Game not found", 404)
                if game_row["status"] != "active":
                    raise ServiceError(f"Game is {game_row['status']}", 409)
                current_turn = game_row["current_turn"]
                if orders_doc.get("turn") != current_turn:
                    raise ServiceError(
                        f"Orders are for turn {orders_doc.get('turn')}, "
                        f"current turn is {current_turn}",
                        409,
                    )

                # Engine-validate each order against the start-of-turn state
                state = repository.load_state(conn, game_id, current_turn)
                game = self._serializer.dict_to_game(state)
                errors = self._validate_orders(game, player_id, orders_doc)
                if errors:
                    raise ServiceError("; ".join(errors), 422)

                orders_doc["player_id"] = player_id
                with conn:
                    repository.save_orders(
                        conn, game_id, current_turn, player_id, orders_doc
                    )
                processed = self._maybe_process_turn(conn, game_id)
            finally:
                conn.close()

        if processed:
            self._run_ai_players(game_id)
        return {"accepted": True, "turn_processed": processed}

    def force_turn(self, game_id: str) -> Dict[str, Any]:
        """Process the current turn with whatever orders exist."""
        with self._lock(game_id):
            conn = connect(self.db_path)
            try:
                game_row = repository.get_game(conn, game_id)
                if game_row is None:
                    raise ServiceError("Game not found", 404)
                if game_row["status"] != "active":
                    raise ServiceError(f"Game is {game_row['status']}", 409)
                self._process_turn(conn, game_id)
            finally:
                conn.close()
        self._run_ai_players(game_id)
        return {"turn_processed": True}

    def _validate_orders(
        self, game: GameState, player_id: int, orders_doc: Dict[str, Any]
    ) -> List[str]:
        """Run engine validators without executing. Returns error strings."""
        processor = TurnProcessor(game)
        player_orders = self._serializer.dict_to_orders(
            {**orders_doc, "player_id": player_id}
        )
        errors = []
        for order in player_orders.orders:
            handler = processor._handlers.get(type(order))
            if handler is None:
                errors.append(f"Unknown order type {type(order).__name__}")
                continue
            error = handler[0](order, player_id)
            if error:
                errors.append(error)
        return errors

    def _maybe_process_turn(self, conn, game_id: str) -> bool:
        """Process the turn if all non-eliminated players have submitted."""
        game_row = repository.get_game(conn, game_id)
        current_turn = game_row["current_turn"]
        state = repository.load_state(conn, game_id, current_turn)
        game = self._serializer.dict_to_game(state)
        active_ids = {p.id for p in game.players if not p.eliminated}
        submitted = set(
            repository.get_submitted_player_ids(conn, game_id, current_turn)
        )
        if active_ids - submitted:
            return False
        self._process_turn(conn, game_id)
        return True

    def _process_turn(self, conn, game_id: str) -> None:
        game_row = repository.get_game(conn, game_id)
        current_turn = game_row["current_turn"]
        state = repository.load_state(conn, game_id, current_turn)
        game = self._serializer.dict_to_game(state)

        all_orders = []
        for player in game.players:
            if player.eliminated:
                continue
            doc = repository.get_orders(conn, game_id, current_turn, player.id)
            if doc:
                all_orders.append(self._serializer.dict_to_orders(doc))

        processor = TurnProcessor(game)
        results = processor.process_full_turn(all_orders)

        with conn:
            repository.save_state(
                conn, game_id, game.turn, self._serializer.game_to_dict(game)
            )
            self._store_views(conn, game_id, game, results)
            repository.set_current_turn(conn, game_id, game.turn)
            if game.status == "finished":
                repository.set_game_status(conn, game_id, "finished")

    def _store_views(
        self,
        conn,
        game_id: str,
        game: GameState,
        results: Optional[List[TurnResult]],
    ) -> None:
        """Compute and store each player's fog-filtered view of `game.turn`."""
        scanner = Scanner(game.ship_designs)
        results_by_player = {r.player_id: r for r in (results or [])}
        for player in game.players:
            scan = scanner.calculate_visibility(game.galaxy, game.fleets, player, game.minefields)
            result = results_by_player.get(player.id)
            events = [
                e
                for e in game.events
                if e.player_id is None or e.player_id == player.id
            ]
            view = self._serializer.turn_result_to_dict(
                game,
                player.id,
                scan,
                order_results=result.order_results if result else None,
                events=events,
            )
            repository.save_turn_result(conn, game_id, game.turn, player.id, view)

    # --- AI players ---

    def _run_ai_players(self, game_id: str) -> None:
        """Have every AI player compute and submit orders for the current turn.

        The bot consumes the same JSON view and produces the same JSON orders
        document as any external client. Falls back to empty orders when the
        bot package is not installed.
        """
        conn = connect(self.db_path)
        try:
            game_row = repository.get_game(conn, game_id)
            if game_row is None or game_row["status"] != "active":
                return
            current_turn = game_row["current_turn"]
            ai_rows = [
                p for p in repository.get_players(conn, game_id) if p["is_ai"]
            ]
            views = {}
            for row in ai_rows:
                view = repository.load_turn_result(
                    conn, game_id, current_turn, row["player_id"]
                )
                if view is not None:
                    views[row["player_id"]] = view
        finally:
            conn.close()

        try:
            from stars_bot.bot import compute_orders
        except ImportError:
            def compute_orders(view):
                return {"turn": view["turn"], "orders": []}

        for player_id, view in views.items():
            try:
                orders_doc = compute_orders(view)
                self.submit_orders(game_id, player_id, orders_doc)
            except ServiceError:
                # An AI must never wedge the game: fall back to empty orders;
                # if even that fails (e.g. game just finished), skip the AI.
                try:
                    self.submit_orders(
                        game_id, player_id, {"turn": view["turn"], "orders": []}
                    )
                except ServiceError:
                    pass
