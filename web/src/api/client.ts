// Thin typed fetch wrapper over the server API.
// Types come from src/api/types.gen.ts (npm run gen:api).

import type { components } from "./types.gen";

export type PlayerView = components["schemas"]["PlayerViewResponse"];
export type PlanetView = components["schemas"]["PlanetView"];
export type FleetView = components["schemas"]["FleetView"];
export type DesignView = components["schemas"]["DesignView"];
export type DesignStats = components["schemas"]["DesignStats"];
export type HullView = components["schemas"]["HullView"];
export type ComponentView = components["schemas"]["ComponentView"];
export type PreviewDesignResponse = components["schemas"]["PreviewDesignResponse"];
export type EventView = components["schemas"]["EventView"];
export type GameMeta = components["schemas"]["GameMeta"];
export type GameListEntry = components["schemas"]["GameListEntry"];
export type OrdersDocument = components["schemas"]["OrdersDocument"];
export type Order = OrdersDocument["orders"][number];
export type WaypointTask = components["schemas"]["WaypointTask"];
export type Waypoint = components["schemas"]["Waypoint"];
export type ProductionItem = components["schemas"]["ProductionItemModel"];
export type CreateGameResponse = components["schemas"]["CreateGameResponse"];
export type JoinGameResponse = components["schemas"]["JoinGameResponse"];
export type RaceDoc = components["schemas"]["RaceView"];
export type PreviewRaceResponse = components["schemas"]["PreviewRaceResponse"];
export type BattlePlan = components["schemas"]["BattlePlanModel"];
export type BattleView = components["schemas"]["BattleView"];
export type ScoreSnapshot = components["schemas"]["ScoreSnapshotView"];
export type VictoryConditions = components["schemas"]["VictoryConditionsView"];
// Contract literal unions (mirror schemas.py)
export type BattleTactic = "attack" | "disengage";
export type TargetPriority = "any" | "armed" | "unarmed" | "starbase";
export type RelationStance = "friend" | "neutral" | "enemy";

export interface Session {
  gameId: string;
  playerId: number;
  token: string;
}

const SESSION_KEY = "stars.session";
// Archive of every session ever entered, keyed by gameId. Leaving a game
// keeps its token here so the lobby can still resume or delete it.
const SESSIONS_KEY = "stars.sessions";

export function loadSession(): Session | null {
  const raw = localStorage.getItem(SESSION_KEY);
  return raw ? (JSON.parse(raw) as Session) : null;
}

export function loadSessionArchive(): Record<string, Session> {
  const raw = localStorage.getItem(SESSIONS_KEY);
  return raw ? (JSON.parse(raw) as Record<string, Session>) : {};
}

export function dropFromSessionArchive(gameId: string): void {
  const archive = loadSessionArchive();
  delete archive[gameId];
  localStorage.setItem(SESSIONS_KEY, JSON.stringify(archive));
}

export function saveSession(session: Session | null): void {
  if (session) {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    const archive = loadSessionArchive();
    archive[session.gameId] = session;
    localStorage.setItem(SESSIONS_KEY, JSON.stringify(archive));
  } else {
    localStorage.removeItem(SESSION_KEY);
  }
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string>),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  listGames: () => request<GameListEntry[]>("/api/games"),

  createGame: (body: {
    name: string;
    galaxy_size: string;
    seed?: number | null;
    players: { name: string; is_ai: boolean; race?: RaceDoc | null }[];
    // Omit (or null) for the engine's standard table: own 60% of planets
    victory_conditions?: VictoryConditions | null;
  }) =>
    request<CreateGameResponse>("/api/games", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  joinGame: (gameId: string, name?: string, race?: RaceDoc | null) =>
    request<JoinGameResponse>(`/api/games/${gameId}/join`, {
      method: "POST",
      body: JSON.stringify({ name: name ?? null, race: race ?? null }),
    }),

  previewRace: (race: RaceDoc) =>
    request<PreviewRaceResponse>("/api/preview-race", {
      method: "POST",
      body: JSON.stringify({ race }),
    }),

  gameMeta: (gameId: string) => request<GameMeta>(`/api/games/${gameId}`),

  deleteGame: (gameId: string, token: string) =>
    request<{ deleted: boolean; game_id: string }>(
      `/api/games/${gameId}`,
      { method: "DELETE" },
      token,
    ),

  view: (s: Session) =>
    request<PlayerView>(`/api/games/${s.gameId}/view`, {}, s.token),

  turnView: (s: Session, turn: number) =>
    request<PlayerView>(`/api/games/${s.gameId}/turns/${turn}/view`, {}, s.token),

  submitOrders: (s: Session, doc: OrdersDocument) =>
    request<{ accepted: boolean; turn_processed: boolean }>(
      `/api/games/${s.gameId}/orders`,
      { method: "PUT", body: JSON.stringify(doc) },
      s.token,
    ),

  forceTurn: (s: Session) =>
    request<{ turn_processed: boolean }>(
      `/api/games/${s.gameId}/force-turn`,
      { method: "POST" },
      s.token,
    ),

  previewDesign: (
    s: Session,
    body: { name: string; hull_id: number; slot_fills: (number | null)[] },
  ) =>
    request<PreviewDesignResponse>(
      `/api/games/${s.gameId}/preview-design`,
      { method: "POST", body: JSON.stringify(body) },
      s.token,
    ),
};
