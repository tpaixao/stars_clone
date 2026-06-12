"""API-level e2e: two http_runner bots play each other through the REST API."""

import threading

import pytest
from fastapi.testclient import TestClient

from stars_bot.http_runner import play_via_http
from stars_server.app import create_app


@pytest.fixture()
def app(tmp_path):
    return create_app(db_path=str(tmp_path / "e2e.db"))


def asgi_client(app):
    # TestClient is a sync httpx.Client wired to the ASGI app in-process
    return TestClient(app)


def test_two_http_bots_play_twenty_turns(app):
    with asgi_client(app) as setup:
        created = setup.post(
            "/api/games",
            json={
                "name": "bot vs bot",
                "galaxy_size": "small",
                "seed": 11,
                "players": [
                    {"name": "Runner A", "is_ai": False},
                    {"name": "Runner B", "is_ai": False},
                ],
            },
        ).json()
        game_id = created["game_id"]
        joined = setup.post(f"/api/games/{game_id}/join", json={}).json()

    def run(token):
        play_via_http(
            "http://testserver",
            game_id,
            token,
            poll_seconds=0.01,
            max_polls=400,
            client=asgi_client(app),
        )

    threads = [
        threading.Thread(target=run, args=(created["token"],)),
        threading.Thread(target=run, args=(joined["token"],)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)

    with asgi_client(app) as check:
        meta = check.get(f"/api/games/{game_id}").json()
        # 400 polls at 2 players is plenty for 20+ turns
        assert meta["current_turn"] >= 20 or meta["status"] == "finished"
