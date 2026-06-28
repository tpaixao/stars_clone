"""Command-line interface for Stars! clone."""

import argparse
import sys
from pathlib import Path

from ..engine.game import create_new_game
from ..engine.turn import TurnProcessor
from ..engine.scanner import Scanner
from ..io.serializer import Serializer
from ..models.orders import PlayerOrders


def cmd_new_game(args: argparse.Namespace) -> int:
    """Create a new game."""
    player_names = args.players.split(",")
    if len(player_names) < 2:
        print("Error: Need at least 2 players (comma-separated)")
        return 1

    game = create_new_game(
        player_names=player_names,
        galaxy_size=args.size,
        seed=args.seed,
    )

    serializer = Serializer()
    output_path = Path(args.output)
    serializer.save_game(game, output_path)

    print(f"Created new game with {len(player_names)} players")
    print(f"Galaxy size: {args.size} ({game.galaxy.width}x{game.galaxy.height} LY)")
    print(f"Planets: {len(game.galaxy.planets)}")
    print(f"Saved to: {output_path}")

    # Generate initial turn files for each player
    scanner = Scanner(game.ship_designs)
    for player in game.players:
        scan_result = scanner.calculate_visibility(game.galaxy, game.fleets, player, game.minefields)
        turn_path = output_path.parent / f"player_{player.id}_turn_{game.turn}.json"
        serializer.save_turn_result(game, player.id, scan_result, turn_path)
        print(f"Generated turn file for {player.name}: {turn_path}")

    return 0


def cmd_process_turn(args: argparse.Namespace) -> int:
    """Process a turn with submitted orders."""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}")
        return 1

    serializer = Serializer()
    game = serializer.load_game(game_path)
    print(f"Loaded game at turn {game.turn}")

    # Load orders for each player
    all_orders: list[PlayerOrders] = []
    for player in game.players:
        orders_path = game_path.parent / f"player_{player.id}_orders.json"
        if orders_path.exists():
            orders = serializer.load_orders(orders_path)
            all_orders.append(orders)
            print(f"Loaded {len(orders.orders)} orders from {player.name}")
        else:
            # No orders submitted - empty order list
            all_orders.append(PlayerOrders(player.id, game.turn, []))
            print(f"No orders file for {player.name}")

    # Process the turn
    processor = TurnProcessor(game)
    results = processor.process_full_turn(all_orders)

    # Report results
    for result in results:
        player = game.get_player(result.player_id)
        player_name = player.name if player else f"Player {result.player_id}"
        print(f"\n{player_name} order results:")
        for order_result in result.order_results:
            status = "OK" if order_result.success else "FAILED"
            print(f"  [{status}] {order_result.message}")

    # Save updated game state
    serializer.save_game(game, game_path)
    print(f"\nGame advanced to turn {game.turn}")

    # Generate turn result files
    scanner = Scanner(game.ship_designs)
    for player in game.players:
        scan_result = scanner.calculate_visibility(game.galaxy, game.fleets, player, game.minefields)
        turn_path = game_path.parent / f"player_{player.id}_turn_{game.turn}.json"

        # Find order results for this player
        player_results = None
        for result in results:
            if result.player_id == player.id:
                player_results = result.order_results
                break

        serializer.save_turn_result(
            game, player.id, scan_result, turn_path, player_results
        )
        print(f"Generated turn file: {turn_path}")

    return 0


def cmd_show_state(args: argparse.Namespace) -> int:
    """Show game state for a player."""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}")
        return 1

    serializer = Serializer()
    game = serializer.load_game(game_path)

    player = game.get_player(args.player)
    if not player:
        print(f"Error: Player {args.player} not found")
        return 1

    print(f"=== {player.name}'s View - Turn {game.turn} ===\n")

    # Calculate visibility
    scanner = Scanner(game.ship_designs)
    scan_result = scanner.calculate_visibility(game.galaxy, game.fleets, player, game.minefields)

    # Show owned planets
    my_planets = [p for p in scan_result.visible_planets if p.owner_id == player.id]
    print(f"My Planets ({len(my_planets)}):")
    for planet in my_planets:
        hw = " (Homeworld)" if planet.id == player.home_world_id else ""
        print(f"  {planet.name}{hw} @ ({planet.x:.1f}, {planet.y:.1f})")
        print(f"    Population: {planet.population:,}")
        print(f"    Minerals: Fe={planet.ironium} Bo={planet.boranium} Ge={planet.germanium}")

    # Show owned fleets
    my_fleets = [f for f in scan_result.visible_fleets if f.owner_id == player.id]
    print(f"\nMy Fleets ({len(my_fleets)}):")
    for fleet in my_fleets:
        print(f"  {fleet.name} @ ({fleet.x:.1f}, {fleet.y:.1f})")
        print(f"    Ships: {len(fleet.ships)}, Fuel: {fleet.get_total_fuel()}")
        if fleet.is_moving():
            wp = fleet.waypoints[0]
            extra = (
                f" (+{len(fleet.waypoints) - 1} more)"
                if len(fleet.waypoints) > 1
                else ""
            )
            print(f"    Moving to ({wp.x:.1f}, {wp.y:.1f}) at Warp {wp.warp_speed}{extra}")

    # Show scanned planets
    scanned_planets = [p for p in scan_result.visible_planets if p.owner_id != player.id]
    if scanned_planets:
        print(f"\nScanned Planets ({len(scanned_planets)}):")
        for planet in scanned_planets:
            owner = f"Owner: {planet.owner_id}" if planet.owner_id else "Uncolonized"
            print(f"  {planet.name} @ ({planet.x:.1f}, {planet.y:.1f}) - {owner}")

    # Show scanned fleets
    scanned_fleets = [f for f in scan_result.visible_fleets if f.owner_id != player.id]
    if scanned_fleets:
        print(f"\nScanned Fleets ({len(scanned_fleets)}):")
        for fleet in scanned_fleets:
            print(f"  {fleet.name} (Player {fleet.owner_id}) @ ({fleet.x:.1f}, {fleet.y:.1f})")

    return 0


def cmd_create_orders(args: argparse.Namespace) -> int:
    """Create a sample orders file for a player."""
    game_path = Path(args.game)
    if not game_path.exists():
        print(f"Error: Game file not found: {game_path}")
        return 1

    serializer = Serializer()
    game = serializer.load_game(game_path)

    player = game.get_player(args.player)
    if not player:
        print(f"Error: Player {args.player} not found")
        return 1

    # Create empty orders file
    orders = PlayerOrders(player.id, game.turn, [])
    orders_path = game_path.parent / f"player_{player.id}_orders.json"
    serializer.save_orders(orders, orders_path)
    print(f"Created orders file: {orders_path}")
    print("Edit this file to add orders, then run 'stars process-turn'")

    return 0


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        prog="stars",
        description="Stars! Clone - A minimal turn-based space 4X game",
    )
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # new-game command
    new_parser = subparsers.add_parser("new-game", help="Create a new game")
    new_parser.add_argument(
        "--players", "-p",
        required=True,
        help="Comma-separated player names (e.g., 'Alice,Bob')",
    )
    new_parser.add_argument(
        "--size", "-s",
        choices=["small", "medium", "large"],
        default="medium",
        help="Galaxy size (default: medium)",
    )
    new_parser.add_argument(
        "--seed",
        type=int,
        help="Random seed for reproducibility",
    )
    new_parser.add_argument(
        "--output", "-o",
        default="game.json",
        help="Output file path (default: game.json)",
    )

    # process-turn command
    turn_parser = subparsers.add_parser("process-turn", help="Process a turn")
    turn_parser.add_argument(
        "--game", "-g",
        default="game.json",
        help="Game file path (default: game.json)",
    )

    # show-state command
    show_parser = subparsers.add_parser("show-state", help="Show player's game state")
    show_parser.add_argument(
        "--game", "-g",
        default="game.json",
        help="Game file path (default: game.json)",
    )
    show_parser.add_argument(
        "--player", "-p",
        type=int,
        required=True,
        help="Player ID to show state for",
    )

    # create-orders command
    orders_parser = subparsers.add_parser("create-orders", help="Create empty orders file")
    orders_parser.add_argument(
        "--game", "-g",
        default="game.json",
        help="Game file path (default: game.json)",
    )
    orders_parser.add_argument(
        "--player", "-p",
        type=int,
        required=True,
        help="Player ID to create orders for",
    )

    args = parser.parse_args()

    if args.command == "new-game":
        return cmd_new_game(args)
    elif args.command == "process-turn":
        return cmd_process_turn(args)
    elif args.command == "show-state":
        return cmd_show_state(args)
    elif args.command == "create-orders":
        return cmd_create_orders(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
