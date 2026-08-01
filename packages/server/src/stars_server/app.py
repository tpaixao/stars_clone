"""FastAPI application: thin HTTP shell over GameService.

Run with: uv run uvicorn stars_server.app:app --port 8000
(single worker only — turn processing relies on in-process locks).
"""

from __future__ import annotations

import os
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse

from . import schemas
from .service import GameService, ServiceError


def create_app(db_path: Optional[str] = None) -> FastAPI:
    service = GameService(db_path or os.environ.get("STARS_DB", "stars.db"))

    app = FastAPI(title="Stars! Remake Server", version="0.1.0")
    app.state.service = service

    @app.exception_handler(ServiceError)
    async def service_error_handler(request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code, content={"detail": str(exc)}
        )

    def auth(game_id: str, authorization: str = Header(...)) -> dict:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Expected 'Authorization: Bearer <token>'")
        return service.authenticate(game_id, token)

    @app.post("/api/games", response_model=schemas.CreateGameResponse)
    def create_game(body: schemas.CreateGameRequest):
        return service.create_game(
            name=body.name,
            galaxy_size=body.galaxy_size,
            players=[p.model_dump() for p in body.players],
            seed=body.seed,
            victory_conditions=(
                body.victory_conditions.model_dump()
                if body.victory_conditions
                else None
            ),
        )

    @app.get("/api/games", response_model=list[schemas.GameListEntry])
    def list_games():
        return service.list_games()

    @app.post("/api/games/{game_id}/join", response_model=schemas.JoinGameResponse)
    def join_game(game_id: str, body: schemas.JoinGameRequest | None = None):
        name = body.name if body else None
        race = body.race.model_dump() if body and body.race else None
        return service.join_game(game_id, name, race)

    @app.post("/api/preview-race", response_model=schemas.PreviewRaceResponse)
    def preview_race(body: schemas.PreviewRaceRequest):
        return service.preview_race(body.race.model_dump())

    @app.get("/api/games/{game_id}", response_model=schemas.GameMeta)
    def game_meta(game_id: str):
        return service.get_meta(game_id)

    @app.delete("/api/games/{game_id}", response_model=schemas.DeleteGameResponse)
    def delete_game(game_id: str, identity: dict = Depends(auth)):
        if not identity["is_creator"]:
            raise HTTPException(403, "Only the game creator can delete a game")
        return service.delete_game(game_id)

    @app.get("/api/games/{game_id}/view", response_model=schemas.PlayerViewResponse)
    def get_view(game_id: str, identity: dict = Depends(auth)):
        return service.get_view(game_id, identity["player_id"])

    @app.get(
        "/api/games/{game_id}/turns/{turn}/view",
        response_model=schemas.PlayerViewResponse,
    )
    def get_turn_view(game_id: str, turn: int, identity: dict = Depends(auth)):
        return service.get_view(game_id, identity["player_id"], turn=turn)

    @app.get("/api/games/{game_id}/orders", response_model=Optional[schemas.OrdersDocument])
    def get_orders(game_id: str, identity: dict = Depends(auth)):
        return service.get_staged_orders(game_id, identity["player_id"])

    @app.put("/api/games/{game_id}/orders", response_model=schemas.SubmitOrdersResponse)
    def put_orders(
        game_id: str,
        body: schemas.OrdersDocument,
        identity: dict = Depends(auth),
    ):
        return service.submit_orders(
            game_id, identity["player_id"], body.model_dump()
        )

    @app.post(
        "/api/games/{game_id}/preview-design",
        response_model=schemas.PreviewDesignResponse,
    )
    def preview_design(
        game_id: str,
        body: schemas.PreviewDesignRequest,
        identity: dict = Depends(auth),
    ):
        return service.preview_design(
            game_id,
            identity["player_id"],
            name=body.name,
            hull_id=body.hull_id,
            slot_fills=body.slot_fills,
        )

    @app.post("/api/games/{game_id}/force-turn")
    def force_turn(game_id: str, identity: dict = Depends(auth)):
        if not identity["is_creator"]:
            raise HTTPException(403, "Only the game creator can force a turn")
        return service.force_turn(game_id)

    return app


app = create_app()
