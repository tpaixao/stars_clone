// The battle VCR's model layer: a BattleRecord replayed step by step.
//
// The engine's log is a list of rounds, each a list of actions. The VCR
// needs the state *between* actions, so this walks the log once and
// materialises one frame per beat: frame 0 is the deployment (before the
// first round), then one frame per round opening (the range closes) and
// one per action. Everything here is pure — no view, no React — so the
// component only has to draw a frame.

import type { BattleView } from "../api/client";

export type BattleAction = BattleView["rounds"][number]["actions"][number];

export interface ReplayStep {
  round: number; // 1-based; 0 = deployment, before any shot
  range: number;
  action: BattleAction | null; // null = the round's opening beat
}

/** One token as of a frame. Damage is cumulative; the flags are per-frame. */
export interface TokenState {
  ships: number;
  armorDamage: number;
  shieldDamage: number;
  fled: boolean;
  firing: boolean; // fired on this frame
  hit: boolean; // was shot on this frame
  lostNow: number; // ships destroyed on this frame
}

export interface ReplayFrame {
  step: ReplayStep;
  tokens: Record<number, TokenState>;
}

function quiet(tokens: Record<number, TokenState>): Record<number, TokenState> {
  const next: Record<number, TokenState> = {};
  for (const [id, t] of Object.entries(tokens)) {
    next[Number(id)] = { ...t, firing: false, hit: false, lostNow: 0 };
  }
  return next;
}

/**
 * Every frame of a battle, oldest first (index 0 = deployment).
 *
 * Ship counts are derived by subtracting each action's `ships_destroyed`
 * from `count_start`; by the last frame that lands on the record's
 * `count_end` (the engine counts a ship destroyed exactly once).
 */
export function buildFrames(battle: BattleView): ReplayFrame[] {
  const rounds = battle.rounds ?? [];
  const startRange = rounds[0]?.range ?? 0;

  let tokens: Record<number, TokenState> = {};
  for (const t of battle.tokens ?? []) {
    tokens[t.token_id] = {
      ships: t.count_start,
      armorDamage: 0,
      shieldDamage: 0,
      fled: false,
      firing: false,
      hit: false,
      lostNow: 0,
    };
  }

  const frames: ReplayFrame[] = [
    { step: { round: 0, range: startRange, action: null }, tokens },
  ];

  for (const round of rounds) {
    tokens = quiet(tokens);
    frames.push({
      step: { round: round.round, range: round.range, action: null },
      tokens,
    });
    for (const action of round.actions ?? []) {
      tokens = quiet(tokens);
      const actor = tokens[action.token_id];
      if (action.kind === "flee") {
        if (actor) actor.fled = true;
      } else {
        if (actor) actor.firing = true;
        const target =
          action.target_id != null ? tokens[action.target_id] : undefined;
        if (target) {
          target.hit = true;
          target.armorDamage += action.damage_armor;
          target.shieldDamage += action.damage_shields;
          target.lostNow = action.ships_destroyed;
          target.ships = Math.max(0, target.ships - action.ships_destroyed);
        }
      }
      frames.push({
        step: { round: round.round, range: round.range, action },
        tokens,
      });
    }
  }
  return frames;
}

/** How long a frame should linger during playback, in ms at 1x. */
export function frameDuration(step: ReplayStep): number {
  if (!step.action) return step.round === 0 ? 900 : 550;
  return step.action.kind === "flee" ? 700 : 850;
}

/**
 * One action as a sentence. `label` turns a token id into a name — the
 * battle report and the VCR caption share this so they never drift.
 */
export function actionText(
  action: BattleAction,
  label: (id: number | null | undefined) => string,
): string {
  if (action.kind === "flee") {
    return `${label(action.token_id)} disengaged and fled.`;
  }
  const damage: string[] = [];
  if (action.damage_shields > 0) damage.push(`${action.damage_shields} to shields`);
  if (action.damage_armor > 0) damage.push(`${action.damage_armor} to armor`);
  const dealt = damage.length > 0 ? damage.join(", ") : "no damage";
  const kills =
    action.ships_destroyed > 0 ? ` — ${action.ships_destroyed} destroyed` : "";
  const weapon = action.weapon === "torpedo" ? "torpedoes" : `${action.weapon}s`;
  return `${label(action.token_id)} fired ${weapon} at ${label(
    action.target_id,
  )}: ${dealt}${kills}`;
}
