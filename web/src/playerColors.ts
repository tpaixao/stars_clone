// One colour per player, assigned by their order in the view's public
// roster so the score graph and the battle VCR agree on who is who.

import type { PlayerView } from "./api/client";

export const PLAYER_COLORS = [
  "#4ea1ff",
  "#ff6b6b",
  "#ffd166",
  "#06d6a0",
  "#c77dff",
  "#f78c6b",
];

export function playerColor(view: PlayerView, playerId: number): string {
  const index = (view.players ?? []).findIndex((p) => p.id === playerId);
  return PLAYER_COLORS[(index < 0 ? 0 : index) % PLAYER_COLORS.length];
}

export function playerName(view: PlayerView, playerId: number): string {
  return (
    (view.players ?? []).find((p) => p.id === playerId)?.name ??
    `player ${playerId}`
  );
}
