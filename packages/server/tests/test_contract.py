"""Contract test: engine Serializer output must validate against API schemas.

If a model field is added in the engine but not mirrored in
stars_server.schemas (or vice versa), this fails.
"""

from stars.engine.game import create_new_game
from stars.engine.scanner import Scanner
from stars.engine.turn import TurnProcessor
from stars.io.serializer import Serializer
from stars.models.fleet import Waypoint
from stars.models.orders import MoveOrder, PlayerOrders

from stars_server.schemas import PlayerViewResponse


def test_player_view_matches_schema():
    game = create_new_game(["Alice", "Bob"], galaxy_size="small", seed=5)
    serializer = Serializer()

    # Play a turn so order_results and events are populated
    fleet = game.get_player_fleets(1)[0]
    orders = PlayerOrders(
        player_id=1,
        turn=1,
        orders=[
            MoveOrder(
                fleet_id=fleet.id,
                waypoints=[Waypoint(x=fleet.x + 3, y=fleet.y, warp_speed=5)],
            )
        ],
    )
    processor = TurnProcessor(game)
    results = processor.process_full_turn([orders])

    scanner = Scanner(game.ship_designs)
    for player in game.players:
        scan = scanner.calculate_visibility(game.galaxy, game.fleets, player)
        result = next(r for r in results if r.player_id == player.id) if player.id == 1 else None
        view = serializer.turn_result_to_dict(
            game,
            player.id,
            scan,
            order_results=result.order_results if result else None,
            events=game.events,
        )
        validated = PlayerViewResponse.model_validate(view)
        # Round-trip must not lose top-level keys the engine emitted
        dumped = validated.model_dump(exclude_none=True)
        for key in view:
            if view[key] is not None:
                assert key in dumped, f"schema dropped engine key: {key}"
