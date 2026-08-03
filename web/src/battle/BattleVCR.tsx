// Battle VCR: replays one BattleRecord beat by beat.
//
// Pure UI over the engine's log (see battle/replay.ts) — the client never
// re-derives combat, it only draws what the record already says happened.
// The stage is a schematic of the M5 model rather than a starfield: the
// viewer's tokens on the left, everyone else's on the right, and the two
// columns close in on each other as the battle range drops round by round.

import { useEffect, useMemo, useState } from "react";
import type { BattleView, PlayerView } from "../api/client";
import { useIsMobile } from "../mobile/useIsMobile";
import { playerColor, playerName } from "../playerColors";
import { actionText, buildFrames, frameDuration, type TokenState } from "./replay";

type Token = BattleView["tokens"][number];

const SPEEDS = [0.5, 1, 2, 4];

const CARD_H = 46;
const ROW_GAP = 10;
const TOP = 30;
const MARGIN = 8;

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

export function BattleVCR({
  battle,
  view,
  onClose,
}: {
  battle: BattleView;
  view: PlayerView;
  onClose: () => void;
}) {
  const compact = useIsMobile();
  const frames = useMemo(() => buildFrames(battle), [battle]);
  const [index, setIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [playing, setPlaying] = useState(frames.length > 1);
  const last = frames.length - 1;

  // Playback clock: each frame lingers for as long as it is worth reading.
  useEffect(() => {
    if (!playing) return;
    if (index >= last) {
      setPlaying(false);
      return;
    }
    const ms = frameDuration(frames[index].step) / speed;
    const timer = setTimeout(() => setIndex((i) => i + 1), ms);
    return () => clearTimeout(timer);
  }, [playing, index, last, frames, speed]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setPlaying(false);
        setIndex((i) => Math.min(last, i + 1));
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setPlaying(false);
        setIndex((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, last]);

  const frame = frames[Math.min(index, last)];
  const tokens = battle.tokens ?? [];
  const designs = new Map((view.ship_designs ?? []).map((d) => [d.id, d]));

  // Sides: mine to the left, everyone else to the right. A battle in the
  // view always has one of my tokens in it, but fall back to the first
  // owner present rather than drawing an empty column.
  const leftOwner = tokens.some((t) => t.owner_id === view.player_id)
    ? view.player_id
    : tokens[0]?.owner_id;
  const left = tokens.filter((t) => t.owner_id === leftOwner);
  const right = tokens.filter((t) => t.owner_id !== leftOwner);

  const width = compact ? 360 : 660;
  const cardW = compact ? 152 : 210;
  const travel = compact ? 36 : 90;
  const height =
    TOP + Math.max(left.length, right.length, 1) * (CARD_H + ROW_GAP) + 6;

  // How far the sides have closed: 0 at the opening range, 1 at range 0.
  const startRange = frames[0].step.range;
  const closed = startRange > 0 ? (startRange - frame.step.range) / startRange : 1;
  const leftX = MARGIN + closed * travel;
  const rightX = width - MARGIN - cardW - closed * travel;

  const rowY = (row: number) => TOP + row * (CARD_H + ROW_GAP);
  const place = (token: Token) => {
    const row = left.indexOf(token);
    return row >= 0
      ? { x: leftX, y: rowY(row), side: "left" as const }
      : { x: rightX, y: rowY(right.indexOf(token)), side: "right" as const };
  };
  const byId = new Map(tokens.map((t) => [t.token_id, t] as const));

  const label = (id: number | null | undefined) => {
    const token = id != null ? byId.get(id) : undefined;
    if (!token) return "?";
    return `${token.design_name} (${playerName(view, token.owner_id)})`;
  };

  const planet =
    battle.planet_id != null
      ? [
          ...view.my_planets,
          ...view.scanned_planets,
          ...(view.known_planets ?? []),
        ].find((p) => p.id === battle.planet_id)
      : undefined;
  const where = planet
    ? `over ${planet.name}`
    : `at (${battle.x.toFixed(0)}, ${battle.y.toFixed(0)})`;

  const action = frame.step.action;
  const caption =
    frame.step.round === 0
      ? `Deployment — ${left.length + right.length} token(s) in range.`
      : action
        ? actionText(action, label)
        : `Round ${frame.step.round} — the range closes to ${frame.step.range}.`;

  const card = (token: Token) => {
    const state: TokenState = frame.tokens[token.token_id];
    const { x, y } = place(token);
    const design = designs.get(token.design_id);
    const armorPool = (design?.armor ?? 0) * token.count_start;
    const shieldPool = (design?.shields ?? 0) * token.count_start;
    const armorLeft = Math.max(0, armorPool - state.armorDamage) / (armorPool || 1);
    const shieldLeft =
      Math.max(0, shieldPool - state.shieldDamage) / (shieldPool || 1);
    const color = playerColor(view, token.owner_id);
    const dead = state.ships === 0;
    const barW = cardW - 16;

    return (
      <g
        key={token.token_id}
        className={[
          "vcr-card",
          dead ? "dead" : "",
          state.fled ? "fled" : "",
          state.firing ? "firing" : "",
        ]
          .filter(Boolean)
          .join(" ")}
        transform={`translate(${x},${y})`}
      >
        <rect
          className="vcr-card-bg"
          width={cardW}
          height={CARD_H}
          rx={6}
          stroke={color}
        />
        <text className="vcr-name" x={8} y={16}>
          {truncate(token.design_name, compact ? 17 : 24)}
          {token.is_starbase ? " ⌂" : ""}
        </text>
        <text className="vcr-count" x={cardW - 8} y={16} textAnchor="end">
          ×{state.ships}
        </text>
        {/* The fate replaces the fleet name — the same line, never stacked. */}
        {dead || state.fled ? (
          <text className="vcr-fate" x={8} y={28}>
            {state.fled ? "FLED" : "DESTROYED"}
          </text>
        ) : (
          <text className="vcr-sub" x={8} y={28}>
            {truncate(token.fleet_name, compact ? 18 : 26)}
          </text>
        )}
        {armorPool > 0 && (
          <>
            {shieldPool > 0 && (
              <>
                <rect className="vcr-bar-bg" x={8} y={32} width={barW} height={3} rx={1.5} />
                <rect
                  className="vcr-bar-shield"
                  x={8}
                  y={32}
                  width={barW * shieldLeft}
                  height={3}
                  rx={1.5}
                />
              </>
            )}
            <rect className="vcr-bar-bg" x={8} y={37} width={barW} height={5} rx={2.5} />
            <rect
              className="vcr-bar-armor"
              x={8}
              y={37}
              width={barW * armorLeft}
              height={5}
              rx={2.5}
            />
          </>
        )}
        {state.hit && (
          <rect
            key={`hit${index}`}
            className="vcr-flash"
            width={cardW}
            height={CARD_H}
            rx={6}
          />
        )}
        {state.lostNow > 0 && (
          <text
            key={`kill${index}`}
            className="vcr-kill"
            x={cardW - 8}
            y={16}
            textAnchor="end"
          >
            −{state.lostNow}
          </text>
        )}
      </g>
    );
  };

  // The shot being fired on this frame, drawn between the two card edges.
  let shot = null;
  if (action && action.kind === "fire" && action.target_id != null) {
    const firer = byId.get(action.token_id);
    const target = byId.get(action.target_id);
    if (firer && target) {
      const a = place(firer);
      const b = place(target);
      const x1 = a.side === "left" ? a.x + cardW : a.x;
      const x2 = a.side === "left" ? b.x : b.x + cardW;
      shot = (
        <line
          key={`shot${index}`}
          className={`vcr-shot ${action.weapon}`}
          x1={x1}
          y1={a.y + CARD_H / 2}
          x2={x2}
          y2={b.y + CARD_H / 2}
          stroke={playerColor(view, firer.owner_id)}
        />
      );
    }
  }

  const losses = new Map<number, number>();
  for (const t of tokens) {
    losses.set(
      t.owner_id,
      (losses.get(t.owner_id) ?? 0) + (t.count_start - t.count_end),
    );
  }

  return (
    <div className="vcr-overlay" onClick={onClose}>
      <div className="vcr" onClick={(e) => e.stopPropagation()}>
        <div className="vcr-header">
          <h2>Battle {where}</h2>
          <span className="muted">turn {battle.turn}</span>
          <span className="spacer" />
          <button onClick={onClose}>Close</button>
        </div>

        <div className="vcr-stage">
          <svg viewBox={`0 0 ${width} ${height}`} className="vcr-svg">
            <text className="vcr-side" x={MARGIN} y={14}>
              {leftOwner != null ? playerName(view, leftOwner) : ""}
            </text>
            <text className="vcr-range" x={width / 2} y={14} textAnchor="middle">
              range {frame.step.range}
            </text>
            <text className="vcr-side" x={width - MARGIN} y={14} textAnchor="end">
              {right.length > 0
                ? [...new Set(right.map((t) => t.owner_id))]
                    .map((id) => playerName(view, id))
                    .join(", ")
                : "—"}
            </text>
            {shot}
            {left.map(card)}
            {right.map(card)}
          </svg>
        </div>

        <p className={`vcr-caption${action?.kind === "fire" ? " fire" : ""}`}>
          {caption}
          {action?.kind === "fire" && action.weapon === "torpedo" && (
            <span className="muted"> · accuracy {Math.round(action.accuracy * 100)}%</span>
          )}
        </p>

        <div className="vcr-controls">
          <button title="Restart" onClick={() => { setPlaying(false); setIndex(0); }}>
            ⏮
          </button>
          <button
            title="Step back"
            disabled={index === 0}
            onClick={() => { setPlaying(false); setIndex((i) => Math.max(0, i - 1)); }}
          >
            ◀
          </button>
          <button
            className="primary"
            title="Play / pause"
            disabled={last === 0}
            onClick={() => {
              if (index >= last) setIndex(0);
              setPlaying((p) => !p);
            }}
          >
            {playing ? "⏸" : "▶"}
          </button>
          <button
            title="Step forward"
            disabled={index >= last}
            onClick={() => { setPlaying(false); setIndex((i) => Math.min(last, i + 1)); }}
          >
            ▶▌
          </button>
          <button
            title="Jump to the end"
            disabled={index >= last}
            onClick={() => { setPlaying(false); setIndex(last); }}
          >
            ⏭
          </button>
          <input
            className="vcr-scrub"
            type="range"
            min={0}
            max={last}
            value={index}
            onChange={(e) => { setPlaying(false); setIndex(Number(e.target.value)); }}
          />
          <select
            value={speed}
            onChange={(e) => setSpeed(Number(e.target.value))}
            title="Playback speed"
          >
            {SPEEDS.map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </select>
        </div>

        <p className="muted vcr-summary">
          {frame.step.round === 0
            ? `${battle.rounds?.length ?? 0} round(s), ${last} beat(s).`
            : `Beat ${index} of ${last}.`}{" "}
          Outcome:{" "}
          {[...losses.entries()]
            .map(([owner, lost]) => `${playerName(view, owner)} lost ${lost} ship(s)`)
            .join(", ")}
          .
        </p>
      </div>
    </div>
  );
}
