// Single useReducer+Context store for the in-game screen.
// Staged orders live here until the player submits the whole document.

import {
  createContext,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import type {
  BattleTactic,
  GameMeta,
  Order,
  OrdersDocument,
  PlayerView,
  ProductionItem,
  RelationStance,
  TargetPriority,
  Waypoint,
  WaypointTask,
} from "../api/client";

export type Selection =
  | { kind: "planet"; id: number }
  | { kind: "fleet"; id: number }
  | null;

export interface GameStateUI {
  view: PlayerView | null;
  meta: GameMeta | null;
  stagedOrders: Order[];
  submitted: boolean;
  selection: Selection;
  // When set, the next map click stages a move order for this fleet
  targetingFleetId: number | null;
  targetingWarp: number;
  // Battle whose log the VCR is replaying (id within this turn's battles)
  replayBattleId: number | null;
  centerOn: { x: number; y: number } | null;
  error: string | null;
}

const initialState: GameStateUI = {
  view: null,
  meta: null,
  stagedOrders: [],
  submitted: false,
  selection: null,
  targetingFleetId: null,
  targetingWarp: 5,
  replayBattleId: null,
  centerOn: null,
  error: null,
};

export type Action =
  | { type: "view_loaded"; view: PlayerView }
  | { type: "meta_loaded"; meta: GameMeta }
  | { type: "new_turn"; view: PlayerView }
  | { type: "select"; selection: Selection }
  | { type: "stage_move"; fleetId: number; x: number; y: number; warp: number }
  | { type: "remove_waypoint"; fleetId: number; index: number }
  | { type: "set_waypoint_warp"; fleetId: number; index: number; warp: number }
  | {
      type: "stage_waypoint_task";
      fleetId: number;
      index: number;
      task: WaypointTask | null;
    }
  | { type: "clear_waypoints"; fleetId: number }
  | { type: "revert_route"; fleetId: number }
  | {
      type: "stage_split";
      fleetId: number;
      shipIds: number[];
      newFleetName: string;
    }
  | { type: "stage_merge"; fleetIds: number[]; targetFleetId: number }
  | { type: "stage_colonize"; fleetId: number; planetId: number }
  | { type: "stage_invade"; fleetId: number; planetId: number; colonists: number }
  | { type: "stage_lay_mines"; fleetId: number; active: boolean }
  | { type: "stage_remote_mine"; fleetId: number; active: boolean }
  | { type: "stage_scrap"; fleetId: number; planetId: number }
  | { type: "stage_detonate" }
  | {
      type: "stage_send_packet";
      planetId: number;
      targetPlanetId: number;
      ironium: number;
      boranium: number;
      germanium: number;
    }
  | { type: "stage_gate_jump"; fleetId: number; targetPlanetId: number }
  | {
      type: "stage_battle_plan";
      fleetId: number;
      tactic: BattleTactic;
      primaryTarget: TargetPriority;
    }
  | { type: "stage_relation"; playerId: number; stance: RelationStance }
  | {
      type: "stage_transfer";
      fleetId: number;
      planetId: number;
      ironium: number;
      boranium: number;
      germanium: number;
      colonists: number;
    }
  | {
      type: "stage_fleet_transfer";
      fleetId: number;
      targetFleetId: number;
      ironium: number;
      boranium: number;
      germanium: number;
      colonists: number;
      fuel: number;
    }
  | { type: "stage_production"; planetId: number; items: ProductionItem[] }
  | { type: "stage_research"; field: string; budgetPct: number }
  | {
      type: "stage_create_design";
      name: string;
      hullId: number;
      slotFills: (number | null)[];
    }
  | { type: "stage_delete_design"; designId: number }
  | { type: "unstage"; index: number }
  | { type: "start_targeting"; fleetId: number; warp: number }
  | { type: "cancel_targeting" }
  | { type: "open_replay"; battleId: number }
  | { type: "close_replay" }
  | { type: "mark_submitted" }
  | { type: "center_on"; x: number; y: number }
  | { type: "center_done" }
  | { type: "error"; message: string | null };

function replaceOrAdd(orders: Order[], match: (o: Order) => boolean, next: Order): Order[] {
  return [...orders.filter((o) => !match(o)), next];
}

/**
 * The route the player is editing for a fleet: the staged one if this turn
 * has any edits, else the route the fleet is already flying (as reported by
 * the server). Editing a waypoint of an underway fleet therefore amends its
 * committed route instead of silently throwing it away.
 */
export function fleetRoute(
  state: GameStateUI,
  fleetId: number,
): { waypoints: Waypoint[]; staged: boolean } {
  const order = state.stagedOrders.find(
    (o) => o.type === "move" && o.fleet_id === fleetId,
  );
  if (order?.type === "move") return { waypoints: order.waypoints, staged: true };
  const fleet = state.view?.my_fleets.find((f) => f.id === fleetId);
  return { waypoints: fleet?.waypoints ?? [], staged: false };
}

/**
 * Stage `waypoints` as the fleet's whole route. An empty route is still an
 * order when the fleet is underway — the engine reads it as "cancel and hold"
 * — but stages nothing when there was no route to cancel.
 */
function stageRoute(
  state: GameStateUI,
  fleetId: number,
  waypoints: Waypoint[],
): GameStateUI {
  const isMove = (o: Order) => o.type === "move" && o.fleet_id === fleetId;
  const flying = state.view?.my_fleets.find((f) => f.id === fleetId);
  if (waypoints.length === 0 && (flying?.waypoints.length ?? 0) === 0) {
    return { ...state, stagedOrders: state.stagedOrders.filter((o) => !isMove(o)) };
  }
  return {
    ...state,
    stagedOrders: replaceOrAdd(state.stagedOrders, isMove, {
      type: "move",
      fleet_id: fleetId,
      waypoints,
    }),
  };
}

function reducer(state: GameStateUI, action: Action): GameStateUI {
  switch (action.type) {
    case "view_loaded": {
      // First load of the session (page open or reload): restore any orders
      // already staged on the server so a refresh doesn't lose them.
      let stagedOrders = state.stagedOrders;
      if (state.view === null && stagedOrders.length === 0) {
        const doc = action.view.staged_orders as OrdersDocument | null | undefined;
        if (doc && doc.turn === action.view.turn) {
          stagedOrders = doc.orders;
        }
      }
      return { ...state, view: action.view, stagedOrders };
    }
    case "meta_loaded": {
      const me = action.meta.players.find(
        (p) => p.player_id === state.view?.player_id,
      );
      return { ...state, meta: action.meta, submitted: me?.submitted ?? state.submitted };
    }
    case "new_turn":
      return {
        ...state,
        view: action.view,
        stagedOrders: [],
        submitted: false,
        targetingFleetId: null,
        // Battle ids restart each turn; a stale replay would show the wrong fight.
        replayBattleId: null,
        error: null,
      };
    case "select":
      return { ...state, selection: action.selection };
    case "stage_move": {
      // Append a waypoint to the end of this fleet's route, continuing the
      // route it is already flying when the turn hasn't touched it yet.
      // Targeting stays active so further clicks keep extending the route.
      const { waypoints } = fleetRoute(state, action.fleetId);
      return stageRoute(state, action.fleetId, [
        ...waypoints,
        { x: action.x, y: action.y, warp_speed: action.warp },
      ]);
    }
    case "remove_waypoint": {
      const { waypoints } = fleetRoute(state, action.fleetId);
      return stageRoute(
        state,
        action.fleetId,
        waypoints.filter((_, i) => i !== action.index),
      );
    }
    case "set_waypoint_warp": {
      const { waypoints } = fleetRoute(state, action.fleetId);
      return stageRoute(
        state,
        action.fleetId,
        waypoints.map((wp, i) =>
          i === action.index ? { ...wp, warp_speed: action.warp } : wp,
        ),
      );
    }
    case "stage_waypoint_task": {
      // Attach (or clear, when task is null) a colonize/transfer task on the
      // indexed waypoint of this fleet's route.
      const { waypoints } = fleetRoute(state, action.fleetId);
      return stageRoute(
        state,
        action.fleetId,
        waypoints.map((wp, i) =>
          i === action.index ? { ...wp, task: action.task } : wp,
        ),
      );
    }
    case "revert_route":
      // Drop this turn's route edits; the fleet flies on as the server has it.
      return {
        ...state,
        targetingFleetId:
          state.targetingFleetId === action.fleetId
            ? null
            : state.targetingFleetId,
        stagedOrders: state.stagedOrders.filter(
          (o) => !(o.type === "move" && o.fleet_id === action.fleetId),
        ),
      };
    case "clear_waypoints":
      return {
        ...stageRoute(state, action.fleetId, []),
        targetingFleetId:
          state.targetingFleetId === action.fleetId
            ? null
            : state.targetingFleetId,
      };
    case "stage_split":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "split" && o.fleet_id === action.fleetId,
          {
            type: "split",
            fleet_id: action.fleetId,
            ship_ids: action.shipIds,
            new_fleet_name: action.newFleetName,
          },
        ),
      };
    case "stage_merge":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "merge" && o.target_fleet_id === action.targetFleetId,
          {
            type: "merge",
            fleet_ids: action.fleetIds,
            target_fleet_id: action.targetFleetId,
          },
        ),
      };
    case "stage_colonize":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "colonize" && o.fleet_id === action.fleetId,
          { type: "colonize", fleet_id: action.fleetId, planet_id: action.planetId },
        ),
      };
    case "stage_invade":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "invade" && o.fleet_id === action.fleetId,
          {
            type: "invade",
            fleet_id: action.fleetId,
            planet_id: action.planetId,
            colonists: action.colonists,
          },
        ),
      };
    case "stage_lay_mines":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "lay_mines" && o.fleet_id === action.fleetId,
          { type: "lay_mines", fleet_id: action.fleetId, active: action.active },
        ),
      };
    case "stage_battle_plan":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "battle_plan" && o.fleet_id === action.fleetId,
          {
            type: "battle_plan",
            fleet_id: action.fleetId,
            tactic: action.tactic,
            primary_target: action.primaryTarget,
          },
        ),
      };
    case "stage_relation":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "relation" && o.player_id === action.playerId,
          {
            type: "relation",
            player_id: action.playerId,
            stance: action.stance,
          },
        ),
      };
    case "stage_remote_mine":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "remote_mine" && o.fleet_id === action.fleetId,
          { type: "remote_mine", fleet_id: action.fleetId, active: action.active },
        ),
      };
    case "stage_scrap":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "scrap" && o.fleet_id === action.fleetId,
          {
            type: "scrap",
            fleet_id: action.fleetId,
            planet_id: action.planetId,
          },
        ),
      };
    case "stage_detonate":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "detonate_minefields",
          { type: "detonate_minefields" },
        ),
      };
    case "stage_send_packet":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "send_packet" && o.planet_id === action.planetId,
          {
            type: "send_packet",
            planet_id: action.planetId,
            target_planet_id: action.targetPlanetId,
            ironium: action.ironium,
            boranium: action.boranium,
            germanium: action.germanium,
          },
        ),
      };
    case "stage_gate_jump":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "gate_jump" && o.fleet_id === action.fleetId,
          {
            type: "gate_jump",
            fleet_id: action.fleetId,
            target_planet_id: action.targetPlanetId,
          },
        ),
      };
    case "stage_transfer":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "transfer" && o.fleet_id === action.fleetId,
          {
            type: "transfer",
            fleet_id: action.fleetId,
            planet_id: action.planetId,
            ironium: action.ironium,
            boranium: action.boranium,
            germanium: action.germanium,
            colonists: action.colonists,
          },
        ),
      };
    case "stage_fleet_transfer":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) =>
            o.type === "fleet_transfer" &&
            o.fleet_id === action.fleetId &&
            o.target_fleet_id === action.targetFleetId,
          {
            type: "fleet_transfer",
            fleet_id: action.fleetId,
            target_fleet_id: action.targetFleetId,
            ironium: action.ironium,
            boranium: action.boranium,
            germanium: action.germanium,
            colonists: action.colonists,
            fuel: action.fuel,
          },
        ),
      };
    case "stage_production":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "production" && o.planet_id === action.planetId,
          { type: "production", planet_id: action.planetId, items: action.items },
        ),
      };
    case "stage_research":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "research",
          {
            type: "research",
            field: action.field as
              | "energy"
              | "weapons"
              | "propulsion"
              | "construction"
              | "electronics"
              | "biotechnology",
            budget_pct: action.budgetPct,
          },
        ),
      };
    case "stage_create_design":
      // Append: a player may stage several new designs in one turn
      return {
        ...state,
        stagedOrders: [
          ...state.stagedOrders,
          {
            type: "create_design",
            name: action.name,
            hull_id: action.hullId,
            slot_fills: action.slotFills,
          },
        ],
      };
    case "stage_delete_design":
      return {
        ...state,
        stagedOrders: replaceOrAdd(
          state.stagedOrders,
          (o) => o.type === "delete_design" && o.design_id === action.designId,
          { type: "delete_design", design_id: action.designId },
        ),
      };
    case "unstage":
      return {
        ...state,
        stagedOrders: state.stagedOrders.filter((_, i) => i !== action.index),
      };
    case "start_targeting":
      return { ...state, targetingFleetId: action.fleetId, targetingWarp: action.warp };
    case "cancel_targeting":
      return { ...state, targetingFleetId: null };
    case "open_replay":
      return { ...state, replayBattleId: action.battleId };
    case "close_replay":
      return { ...state, replayBattleId: null };
    case "mark_submitted":
      return { ...state, submitted: true };
    case "center_on":
      return { ...state, centerOn: { x: action.x, y: action.y } };
    case "center_done":
      return { ...state, centerOn: null };
    case "error":
      return { ...state, error: action.message };
    default:
      return state;
  }
}

const StateContext = createContext<GameStateUI>(initialState);
const DispatchContext = createContext<Dispatch<Action>>(() => {});

export function GameStoreProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  return (
    <StateContext.Provider value={state}>
      <DispatchContext.Provider value={dispatch}>
        {children}
      </DispatchContext.Provider>
    </StateContext.Provider>
  );
}

export function useGameState(): GameStateUI {
  return useContext(StateContext);
}

export function useGameDispatch(): Dispatch<Action> {
  return useContext(DispatchContext);
}
