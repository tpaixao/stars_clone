"""Server API tests: lifecycle, auth, fog of war, turn processing."""

import pytest
from fastapi.testclient import TestClient

from stars_server.app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(db_path=str(tmp_path / "test.db"))
    return TestClient(app)


def create_two_human_game(client, name="Test Game", size="small", seed=42):
    resp = client.post(
        "/api/games",
        json={
            "name": name,
            "galaxy_size": size,
            "seed": seed,
            "players": [
                {"name": "Alice", "is_ai": False},
                {"name": "Bob", "is_ai": False},
            ],
        },
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()
    joined = client.post(f"/api/games/{created['game_id']}/join", json={}).json()
    return created["game_id"], created, joined


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


class TestLifecycle:
    def test_create_join_and_start(self, client):
        game_id, alice, bob = create_two_human_game(client)
        meta = client.get(f"/api/games/{game_id}").json()
        assert meta["status"] == "active"
        assert meta["current_turn"] == 1
        assert len(meta["players"]) == 2

    def test_lobby_until_full(self, client):
        resp = client.post(
            "/api/games",
            json={
                "name": "Lobby Game",
                "galaxy_size": "small",
                "players": [
                    {"name": "Alice", "is_ai": False},
                    {"name": "Bob", "is_ai": False},
                    {"name": "Carol", "is_ai": False},
                ],
            },
        )
        game_id = resp.json()["game_id"]
        assert resp.json()["status"] == "lobby"
        client.post(f"/api/games/{game_id}/join", json={})
        assert client.get(f"/api/games/{game_id}").json()["status"] == "lobby"
        client.post(f"/api/games/{game_id}/join", json={})
        assert client.get(f"/api/games/{game_id}").json()["status"] == "active"

    def test_game_appears_in_list(self, client):
        game_id, _, _ = create_two_human_game(client)
        games = client.get("/api/games").json()
        assert any(g["game_id"] == game_id for g in games)

    def test_cannot_join_full_game(self, client):
        game_id, _, _ = create_two_human_game(client)
        resp = client.post(f"/api/games/{game_id}/join", json={})
        assert resp.status_code == 409


class TestAuth:
    def test_view_requires_token(self, client):
        game_id, _, _ = create_two_human_game(client)
        assert client.get(f"/api/games/{game_id}/view").status_code == 422

    def test_bad_token_rejected(self, client):
        game_id, _, _ = create_two_human_game(client)
        resp = client.get(
            f"/api/games/{game_id}/view", headers=bearer("not-a-real-token")
        )
        assert resp.status_code == 401

    def test_valid_token_gets_view(self, client):
        game_id, alice, _ = create_two_human_game(client)
        resp = client.get(f"/api/games/{game_id}/view", headers=bearer(alice["token"]))
        assert resp.status_code == 200
        view = resp.json()
        assert view["player_id"] == alice["player_id"]
        assert view["turn"] == 1


class TestFogOfWar:
    def test_views_are_player_specific_and_filtered(self, client):
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        view_b = client.get(
            f"/api/games/{game_id}/view", headers=bearer(bob["token"])
        ).json()

        # Each player sees exactly one owned planet (their homeworld)
        assert len(view_a["my_planets"]) == 1
        assert len(view_b["my_planets"]) == 1
        assert view_a["my_planets"][0]["id"] != view_b["my_planets"][0]["id"]

        # Homeworlds are 50+ ly apart and scanners reach 50-60 ly:
        # neither player may see the other's homeworld planet as owned-by-them
        a_visible_ids = {p["id"] for p in view_a["scanned_planets"]}
        for planet in view_a["scanned_planets"]:
            if planet["id"] == view_b["my_planets"][0]["id"]:
                # if in range, it must at least show Bob as owner, never Alice
                assert planet["owner_id"] == bob["player_id"]

        # A player's own fleets never leak into the other's my_fleets
        a_fleet_ids = {f["id"] for f in view_a["my_fleets"]}
        b_fleet_ids = {f["id"] for f in view_b["my_fleets"]}
        assert a_fleet_ids.isdisjoint(b_fleet_ids)


class TestOrdersAndTurns:
    def test_submit_orders_and_process_turn(self, client):
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        fleet = view_a["my_fleets"][0]

        orders_a = {
            "turn": 1,
            "orders": [
                {
                    "type": "move",
                    "fleet_id": fleet["id"],
                    "destination_x": fleet["x"] + 5,
                    "destination_y": fleet["y"],
                    "warp_speed": 5,
                }
            ],
        }
        resp = client.put(
            f"/api/games/{game_id}/orders",
            json=orders_a,
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 200
        assert resp.json() == {"accepted": True, "turn_processed": False}

        meta = client.get(f"/api/games/{game_id}").json()
        submitted = {p["player_id"]: p["submitted"] for p in meta["players"]}
        assert submitted[alice["player_id"]] is True
        assert submitted[bob["player_id"]] is False

        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={"turn": 1, "orders": []},
            headers=bearer(bob["token"]),
        )
        assert resp.json()["turn_processed"] is True

        meta = client.get(f"/api/games/{game_id}").json()
        assert meta["current_turn"] == 2

        # Alice's new view shows her fleet moved and the order result
        view_a2 = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        assert view_a2["turn"] == 2
        moved = next(f for f in view_a2["my_fleets"] if f["id"] == fleet["id"])
        assert moved["x"] == pytest.approx(fleet["x"] + 5)
        assert view_a2["order_results"][0]["success"] is True

    def test_invalid_orders_rejected_with_errors(self, client):
        game_id, alice, bob = create_two_human_game(client)
        view_b = client.get(
            f"/api/games/{game_id}/view", headers=bearer(bob["token"])
        ).json()
        bobs_fleet = view_b["my_fleets"][0]

        # Alice tries to move Bob's fleet
        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "move",
                        "fleet_id": bobs_fleet["id"],
                        "destination_x": 10,
                        "destination_y": 10,
                        "warp_speed": 5,
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 422
        assert "not owned" in resp.json()["detail"]

    def test_orders_replaceable_until_processed(self, client):
        game_id, alice, _ = create_two_human_game(client)
        for warp in (4, 6):
            view = client.get(
                f"/api/games/{game_id}/view", headers=bearer(alice["token"])
            ).json()
            fleet = view["my_fleets"][0]
            client.put(
                f"/api/games/{game_id}/orders",
                json={
                    "turn": 1,
                    "orders": [
                        {
                            "type": "move",
                            "fleet_id": fleet["id"],
                            "destination_x": 20,
                            "destination_y": 20,
                            "warp_speed": warp,
                        }
                    ],
                },
                headers=bearer(alice["token"]),
            )
        staged = client.get(
            f"/api/games/{game_id}/orders", headers=bearer(alice["token"])
        ).json()
        assert staged["orders"][0]["warp_speed"] == 6

    def test_wrong_turn_rejected(self, client):
        game_id, alice, _ = create_two_human_game(client)
        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={"turn": 99, "orders": []},
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 409

    def test_force_turn_creator_only(self, client):
        game_id, alice, bob = create_two_human_game(client)
        resp = client.post(
            f"/api/games/{game_id}/force-turn", headers=bearer(bob["token"])
        )
        assert resp.status_code == 403
        resp = client.post(
            f"/api/games/{game_id}/force-turn", headers=bearer(alice["token"])
        )
        assert resp.status_code == 200
        assert client.get(f"/api/games/{game_id}").json()["current_turn"] == 2

    def test_turn_history_view(self, client):
        game_id, alice, _ = create_two_human_game(client)
        client.post(f"/api/games/{game_id}/force-turn", headers=bearer(alice["token"]))
        client.post(f"/api/games/{game_id}/force-turn", headers=bearer(alice["token"]))
        old = client.get(
            f"/api/games/{game_id}/turns/1/view", headers=bearer(alice["token"])
        )
        assert old.status_code == 200
        assert old.json()["turn"] == 1


class TestAIOpponent:
    def test_game_with_ai_slot_starts_immediately(self, client):
        resp = client.post(
            "/api/games",
            json={
                "name": "vs AI",
                "galaxy_size": "small",
                "seed": 7,
                "players": [
                    {"name": "Human", "is_ai": False},
                    {"name": "Bot", "is_ai": True},
                ],
            },
        )
        assert resp.status_code == 200
        created = resp.json()
        assert created["status"] == "active"

        # AI should already have submitted (empty fallback or real bot)
        meta = client.get(f"/api/games/{created['game_id']}").json()
        ai = next(p for p in meta["players"] if p["is_ai"])
        assert ai["submitted"] is True

        # Human submits -> turn processes automatically
        resp = client.put(
            f"/api/games/{created['game_id']}/orders",
            json={"turn": 1, "orders": []},
            headers=bearer(created["token"]),
        )
        assert resp.json()["turn_processed"] is True
        meta = client.get(f"/api/games/{created['game_id']}").json()
        assert meta["current_turn"] == 2
