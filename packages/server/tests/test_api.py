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

    def test_delete_game_removes_it(self, client):
        game_id, alice, _ = create_two_human_game(client)
        resp = client.delete(f"/api/games/{game_id}", headers=bearer(alice["token"]))
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"deleted": True, "game_id": game_id}
        # Gone from the list and from every per-game endpoint
        assert all(g["game_id"] != game_id for g in client.get("/api/games").json())
        assert client.get(f"/api/games/{game_id}").status_code == 404
        # The player's token is invalidated along with the game
        assert (
            client.get(
                f"/api/games/{game_id}/view", headers=bearer(alice["token"])
            ).status_code
            == 401
        )

    def test_delete_requires_creator(self, client):
        game_id, _, bob = create_two_human_game(client)
        # No token at all -> rejected before reaching the service
        assert client.delete(f"/api/games/{game_id}").status_code == 422
        # A joined (non-creator) player may not delete
        resp = client.delete(f"/api/games/{game_id}", headers=bearer(bob["token"]))
        assert resp.status_code == 403
        assert client.get(f"/api/games/{game_id}").status_code == 200

    def test_delete_missing_game_rejects_token(self, client):
        resp = client.delete(
            "/api/games/does-not-exist", headers=bearer("no-such-token")
        )
        assert resp.status_code == 401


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

    def test_waypoint_task_survives_full_stack(self, client):
        # A move order carrying an on-arrival task must keep the task all the
        # way through schema -> serializer -> engine (regression: the engine's
        # move handler used to drop it).
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        fleet = view_a["my_fleets"][0]
        home = view_a["my_planets"][0]

        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "move",
                        "fleet_id": fleet["id"],
                        "waypoints": [
                            # Warp 2 = 4 LY/turn, so each leg takes a turn.
                            {"x": fleet["x"] + 4, "y": fleet["y"], "warp_speed": 2},
                            {
                                "x": fleet["x"],
                                "y": fleet["y"],
                                "warp_speed": 2,
                                "task": {
                                    "kind": "transfer",
                                    "planet_id": home["id"],
                                    "colonists": 1000,
                                },
                            },
                        ],
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 200, resp.text
        client.put(
            f"/api/games/{game_id}/orders",
            json={"turn": 1, "orders": []},
            headers=bearer(bob["token"]),
        )

        # Turn 2: the first leg is done and the task still rides the
        # remaining waypoint.
        view_a2 = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        moved = next(f for f in view_a2["my_fleets"] if f["id"] == fleet["id"])
        assert moved["waypoints"][0]["task"] == {
            "kind": "transfer",
            "planet_id": home["id"],
            "ironium": 0,
            "boranium": 0,
            "germanium": 0,
            "colonists": 1000,
        }

        # Turn 3: the fleet arrives home and the task fires. The starter
        # scout has no cargo space, so it fails loudly with an event —
        # proving the task executed.
        for token in (alice["token"], bob["token"]):
            client.put(
                f"/api/games/{game_id}/orders",
                json={"turn": 2, "orders": []},
                headers=bearer(token),
            )
        view_a3 = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        assert any(
            e["kind"] == "waypoint_task_failed" for e in view_a3["events"]
        ), view_a3["events"]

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

    def test_lay_mines_order_wired(self, client):
        # The lay_mines order type flows through the schema union and the
        # engine validator (the starter scout has no mine-laying ship).
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        fleet = view_a["my_fleets"][0]

        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {"type": "lay_mines", "fleet_id": fleet["id"], "active": True}
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 422
        assert "mine-laying" in resp.json()["detail"]

    def test_fleet_transfer_order_wired(self, client):
        # The fleet_transfer order flows through the schema union and the
        # engine validator (a fleet can't transfer to itself).
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        fleet = view_a["my_fleets"][0]

        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "fleet_transfer",
                        "fleet_id": fleet["id"],
                        "target_fleet_id": fleet["id"],
                        "fuel": 10,
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 422
        assert "same fleet" in resp.json()["detail"]

    def test_gate_jump_order_wired(self, client):
        # The gate_jump order type flows through the schema union and the
        # engine validator (the starter fleet isn't orbiting a stargate).
        game_id, alice, bob = create_two_human_game(client)
        view_a = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        fleet = view_a["my_fleets"][0]
        home_id = view_a["my_planets"][0]["id"]

        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "gate_jump",
                        "fleet_id": fleet["id"],
                        "target_planet_id": home_id,
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 422
        assert "stargate" in resp.json()["detail"]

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


class TestShipDesigner:
    def test_preview_design_valid(self, client):
        game_id, alice, _ = create_two_human_game(client)
        resp = client.post(
            f"/api/games/{game_id}/preview-design",
            json={"name": "Wasp", "hull_id": 1, "slot_fills": [1, 16, 24]},
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["valid"] is True
        assert body["errors"] == []
        # Compiled stats come straight from the engine
        assert body["stats"]["scanner_range"] == 30.0
        assert body["stats"]["fuel_capacity"] == 50 + 60
        assert body["stats"]["cost_resources"] == 8 + 4 + 3 + 4

    def test_preview_design_reports_errors(self, client):
        game_id, alice, _ = create_two_human_game(client)
        # Cruiser hull needs weapons 7 + construction 6; engine slots empty
        resp = client.post(
            f"/api/games/{game_id}/preview-design",
            json={
                "name": "",
                "hull_id": 6,
                "slot_fills": [None] * 11,
            },
            headers=bearer(alice["token"]),
        )
        body = resp.json()
        assert body["valid"] is False
        assert any("Engine slot" in e for e in body["errors"])
        assert any("Cruiser hull" in e for e in body["errors"])
        # Still compiles for the live stat preview
        assert body["stats"] is not None

    def test_preview_requires_auth(self, client):
        game_id, _, _ = create_two_human_game(client)
        resp = client.post(
            f"/api/games/{game_id}/preview-design",
            json={"name": "X", "hull_id": 1, "slot_fills": [1, None, None]},
        )
        assert resp.status_code == 422

    def test_create_design_via_orders(self, client):
        game_id, alice, bob = create_two_human_game(client)
        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "create_design",
                        "name": "Wasp",
                        "hull_id": 1,
                        "slot_fills": [1, 16, 24],
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 200, resp.text
        # Bob submits too -> turn processes
        client.put(
            f"/api/games/{game_id}/orders",
            json={"turn": 1, "orders": []},
            headers=bearer(bob["token"]),
        )
        view = client.get(
            f"/api/games/{game_id}/view", headers=bearer(alice["token"])
        ).json()
        created = next(d for d in view["ship_designs"] if d["name"] == "Wasp")
        assert created["owner_id"] == view["player_id"]
        assert created["available"] is True
        # Bob cannot see Alice's unscanned design
        bob_view = client.get(
            f"/api/games/{game_id}/view", headers=bearer(bob["token"])
        ).json()
        assert all(d["name"] != "Wasp" for d in bob_view["ship_designs"])

    def test_invalid_design_rejected_at_put(self, client):
        game_id, alice, _ = create_two_human_game(client)
        resp = client.put(
            f"/api/games/{game_id}/orders",
            json={
                "turn": 1,
                "orders": [
                    {
                        "type": "create_design",
                        "name": "Bad",
                        "hull_id": 6,  # tech not met
                        "slot_fills": [None] * 11,
                    }
                ],
            },
            headers=bearer(alice["token"]),
        )
        assert resp.status_code == 422


class TestRaces:
    def test_preview_race_valid_and_invalid(self, client):
        resp = client.post(
            "/api/preview-race",
            json={"race": {"name": "Plain"}},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["valid"] is True
        assert body["points_remaining"] == body["point_budget"]

        resp = client.post(
            "/api/preview-race",
            json={
                "race": {
                    "name": "Greedy",
                    "growth_rate": 0.20,
                    "factory_output": 2,
                    "immunities": ["gravity", "temperature", "radiation"],
                }
            },
        )
        body = resp.json()
        assert body["valid"] is False
        assert any("over budget" in e for e in body["errors"])

    def test_creator_race_shapes_game(self, client):
        race = {
            "name": "Hotworlders",
            "ideal_temperature": 90,
            "temperature_low": 60,
            "temperature_high": 100,
        }
        resp = client.post(
            "/api/games",
            json={
                "name": "Race Game",
                "galaxy_size": "small",
                "seed": 42,
                "players": [
                    {"name": "Alice", "is_ai": False, "race": race},
                    {"name": "AI 1", "is_ai": True},
                ],
            },
        )
        assert resp.status_code == 200, resp.text
        created = resp.json()
        view = client.get(
            f"/api/games/{created['game_id']}/view",
            headers=bearer(created["token"]),
        ).json()
        assert view["race"]["name"] == "Hotworlders"
        assert view["race"]["temperature_low"] == 60
        home = next(
            p for p in view["my_planets"] if p["id"] == view["home_world_id"]
        )
        assert home["temperature"] == 90
        assert home["hab"] == 100

    def test_invalid_race_rejected_at_create(self, client):
        resp = client.post(
            "/api/games",
            json={
                "name": "Bad Race Game",
                "galaxy_size": "small",
                "players": [
                    {
                        "name": "Alice",
                        "is_ai": False,
                        "race": {"name": "Broken", "gravity_low": 90, "gravity_high": 20},
                    },
                    {"name": "AI 1", "is_ai": True},
                ],
            },
        )
        assert resp.status_code == 422
        assert "gravity band" in resp.json()["detail"]

    def test_join_with_race(self, client):
        resp = client.post(
            "/api/games",
            json={
                "name": "Join Race Game",
                "galaxy_size": "small",
                "seed": 42,
                "players": [
                    {"name": "Alice", "is_ai": False},
                    {"name": "Bob", "is_ai": False},
                ],
            },
        )
        game_id = resp.json()["game_id"]
        race = {"name": "Scoopers", "lrts": ["IFE"]}
        joined = client.post(
            f"/api/games/{game_id}/join", json={"name": "Bob", "race": race}
        ).json()
        view = client.get(
            f"/api/games/{game_id}/view", headers=bearer(joined["token"])
        ).json()
        assert view["race"]["name"] == "Scoopers"
        assert view["race"]["lrts"] == ["IFE"]
        assert view["tech_levels"]["propulsion"] == 1  # IFE starting tech

    def test_ai_preset_races_are_wizard_valid(self, client):
        from stars.engine import racewizard
        from stars.io.serializer import Serializer
        from stars_bot.races import AI_PRESETS

        ser = Serializer()
        assert AI_PRESETS, "expected at least one AI preset race"
        for preset in AI_PRESETS:
            _, errors = racewizard.validate_race(ser.dict_to_race(preset))
            assert errors == [], f"{preset['name']}: {errors}"


class TestVictoryConditions:
    """M8: the win table is chosen at creation and public to every player."""

    def _create(self, client, conditions=None):
        body = {
            "name": "Victory Game",
            "galaxy_size": "small",
            "seed": 3,
            "players": [
                {"name": "Alice", "is_ai": False},
                {"name": "Bob", "is_ai": True},
            ],
        }
        if conditions is not None:
            body["victory_conditions"] = conditions
        resp = client.post("/api/games", json=body)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_default_table_when_unspecified(self, client):
        created = self._create(client)
        view = client.get(
            f"/api/games/{created['game_id']}/view",
            headers={"Authorization": f"Bearer {created['token']}"},
        ).json()

        conditions = view["victory_conditions"]
        assert conditions["planet_fraction_enabled"] is True
        assert conditions["planet_fraction"] == 0.60
        assert conditions["tech_enabled"] is False

    def test_custom_table_survives_creation(self, client):
        created = self._create(
            client,
            {
                "planet_fraction": 0.75,
                "planet_fraction_enabled": True,
                "tech_level": 10,
                "tech_fields": 2,
                "tech_enabled": True,
                "score": 5000,
                "score_enabled": False,
                "exceed_second_fraction": 0.3,
                "exceed_second_enabled": True,
                "capital_ships": 50,
                "capital_ships_enabled": False,
                "conditions_needed": 2,
                "min_turns": 10,
            },
        )
        view = client.get(
            f"/api/games/{created['game_id']}/view",
            headers={"Authorization": f"Bearer {created['token']}"},
        ).json()

        conditions = view["victory_conditions"]
        assert conditions["planet_fraction"] == 0.75
        assert conditions["tech_enabled"] is True
        assert conditions["tech_level"] == 10
        assert conditions["exceed_second_enabled"] is True
        assert conditions["conditions_needed"] == 2
        assert conditions["min_turns"] == 10
