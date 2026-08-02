// The star map: a single canvas redrawn on demand (no rAF loop).
// Input runs on pointer events, so one code path covers mouse, touch and pen:
// wheel/pinch = zoom, drag = pan, tap = select / set destination,
// double-tap = zoom in.

import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import type { FleetView, PlanetView } from "../api/client";
import { useCoarsePointer } from "../mobile/useIsMobile";
import { useGameDispatch, useGameState } from "../state/gameStore";
import { MapControls } from "./MapControls";
import {
  fitGalaxy,
  hitTest,
  screenToWorld,
  worldToScreen,
  zoomAt,
  type Transform,
} from "./transform";

/** Tap slop before a press becomes a pan, and the tap radius for hit testing. */
const DRAG_SLOP_PX = 3;
const HIT_RADIUS_MOUSE = 10;
const HIT_RADIUS_TOUCH = 22;
const DOUBLE_TAP_MS = 300;
const DOUBLE_TAP_SLOP_PX = 30;
const DOUBLE_TAP_ZOOM = 1.6;

const COLORS = {
  background: "#06080f",
  own: "#4fd1c5",
  enemy: "#f56565",
  unowned: "#a0aec0",
  known: "#4a5568",
  scanner: "rgba(79, 209, 197, 0.06)",
  scannerEdge: "rgba(79, 209, 197, 0.18)",
  moveLine: "#63b3ed",
  stagedLine: "#ecc94b",
  selection: "#ffffff",
  mineOwn: "rgba(79, 209, 197, 0.10)",
  mineOwnEdge: "rgba(79, 209, 197, 0.40)",
  mineEnemy: "rgba(245, 101, 101, 0.10)",
  mineEnemyEdge: "rgba(245, 101, 101, 0.45)",
  stargateRing: "rgba(246, 224, 94, 0.85)",
};

export function StarMapCanvas() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const transformRef = useRef<Transform | null>(null);
  // Canvas size in CSS pixels. The backing store is this times devicePixelRatio;
  // every other coordinate in this file stays in CSS pixels.
  const sizeRef = useRef({ w: 0, h: 0 });
  // Live pointers by id, so two fingers can be told apart from one.
  const pointersRef = useRef(new Map<number, { x: number; y: number }>());
  const dragRef = useRef<{ sx: number; sy: number; moved: boolean } | null>(null);
  const pinchRef = useRef<{ dist: number; cx: number; cy: number } | null>(null);
  const lastTapRef = useRef<{ t: number; x: number; y: number } | null>(null);
  const state = useGameState();
  const dispatch = useGameDispatch();
  const coarse = useCoarsePointer();
  const hitRadius = coarse ? HIT_RADIUS_TOUCH : HIT_RADIUS_MOUSE;
  const { view, stagedOrders, selection, targetingFleetId, centerOn } = state;

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !view) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const { w: cw, h: ch } = sizeRef.current;
    if (cw === 0 || ch === 0) return;
    // Draw in CSS pixels; the backing store is DPR-scaled for sharpness.
    const dpr = canvas.width / cw;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (!transformRef.current) {
      transformRef.current = fitGalaxy(view.galaxy.width, view.galaxy.height, cw, ch);
    }
    const t = transformRef.current;

    ctx.fillStyle = COLORS.background;
    ctx.fillRect(0, 0, cw, ch);

    // Galaxy bounds
    ctx.strokeStyle = "#1a202c";
    const [bx, by] = worldToScreen(t, 0, 0);
    ctx.strokeRect(bx, by, view.galaxy.width * t.scale, view.galaxy.height * t.scale);

    // Scanner circles around own assets (50 ly planets, design range fleets)
    for (const p of view.my_planets) {
      drawCircle(ctx, t, p.x, p.y, 50, COLORS.scanner, COLORS.scannerEdge);
    }
    const designRange = new Map(view.ship_designs.map((d) => [d.id, d.scanner_range]));
    for (const f of view.my_fleets) {
      const range = Math.max(0, ...f.ships.map((s) => designRange.get(s.design_id) ?? 0));
      if (range > 0) drawCircle(ctx, t, f.x, f.y, range, COLORS.scanner, COLORS.scannerEdge);
    }

    // Active movement routes (one segment per waypoint leg). A fleet with a
    // staged move draws only the dashed staged route below — that order
    // already carries the whole amended route, so drawing both double-lines it.
    const restaged = new Set(
      stagedOrders.filter((o) => o.type === "move").map((o) => o.fleet_id),
    );
    for (const f of view.my_fleets) {
      if (restaged.has(f.id)) continue;
      let px = f.x;
      let py = f.y;
      for (const wp of f.waypoints) {
        drawLine(ctx, t, px, py, wp.x, wp.y, COLORS.moveLine, false);
        px = wp.x;
        py = wp.y;
      }
    }
    // Staged move routes (dashed)
    for (const o of stagedOrders) {
      if (o.type === "move") {
        const fleet = view.my_fleets.find((f) => f.id === o.fleet_id);
        if (fleet) {
          let px = fleet.x;
          let py = fleet.y;
          for (const wp of o.waypoints) {
            drawLine(ctx, t, px, py, wp.x, wp.y, COLORS.stagedLine, true);
            px = wp.x;
            py = wp.y;
          }
        }
      }
    }

    // Minefields (drawn under planets/fleets): own teal, enemy red.
    // The kind is labelled at the centre so a speed trap (which catches
    // fleets a standard field would let past) is not mistaken for one.
    for (const m of view.minefields ?? []) {
      const own = m.owner_id === view.player_id;
      drawCircle(
        ctx,
        t,
        m.x,
        m.y,
        m.radius,
        own ? COLORS.mineOwn : COLORS.mineEnemy,
        own ? COLORS.mineOwnEdge : COLORS.mineEnemyEdge,
      );
      if ((m.kind ?? "standard") !== "standard") {
        const [sx, sy] = worldToScreen(t, m.x, m.y);
        ctx.fillStyle = own ? COLORS.mineOwnEdge : COLORS.mineEnemyEdge;
        ctx.font = "10px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(m.kind === "heavy" ? "heavy" : "speed trap", sx, sy - 4);
        ctx.textAlign = "left";
      }
    }

    // Wormhole mouths: a violet ring, dashed when the mouth wanders
    for (const hole of view.wormholes ?? []) {
      const [sx, sy] = worldToScreen(t, hole.x, hole.y);
      ctx.save();
      ctx.strokeStyle = "#c77dff";
      ctx.lineWidth = 1.5;
      if (hole.stability === "unstable") ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.arc(sx, sy, 7, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // Mineral packets in flight: a small square, red when it is not ours
    for (const packet of view.packets ?? []) {
      const [sx, sy] = worldToScreen(t, packet.x, packet.y);
      ctx.fillStyle =
        packet.owner_id === view.player_id ? "#ffd166" : "#ff6b6b";
      ctx.fillRect(sx - 2.5, sy - 2.5, 5, 5);
    }

    // The Mystery Trader, if anyone can see it
    if (view.trader) {
      const [sx, sy] = worldToScreen(t, view.trader.x, view.trader.y);
      ctx.fillStyle = "#06d6a0";
      ctx.font = "12px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("?", sx, sy + 4);
      ctx.textAlign = "left";
    }

    // Planets: known (faint), scanned, own
    for (const p of view.known_planets ?? []) drawPlanet(ctx, t, p, COLORS.known);
    for (const p of view.scanned_planets) {
      drawPlanet(ctx, t, p, p.owner_id != null ? COLORS.enemy : COLORS.unowned);
    }
    for (const p of view.my_planets) drawPlanet(ctx, t, p, COLORS.own);

    // Stargate marker: a gold ring around any visible gated planet
    for (const p of [...view.my_planets, ...view.scanned_planets]) {
      if (p.has_stargate) {
        drawCircle(ctx, t, p.x, p.y, 4, "rgba(0,0,0,0)", COLORS.stargateRing);
      }
    }

    // Fleets as triangles
    for (const f of view.scanned_fleets) drawFleet(ctx, t, f, COLORS.enemy);
    for (const f of view.my_fleets) drawFleet(ctx, t, f, COLORS.own);

    // Selection ring
    if (selection && view) {
      const obj =
        selection.kind === "planet"
          ? [...view.my_planets, ...view.scanned_planets, ...(view.known_planets ?? [])].find(
              (p) => p.id === selection.id,
            )
          : [...view.my_fleets, ...view.scanned_fleets].find((f) => f.id === selection.id);
      if (obj) {
        const [sx, sy] = worldToScreen(t, obj.x, obj.y);
        ctx.strokeStyle = COLORS.selection;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(sx, sy, 12, 0, Math.PI * 2);
        ctx.stroke();
        ctx.lineWidth = 1;
      }
    }
  }, [view, stagedOrders, selection]);

  /** Match the backing store to the container, in device pixels. */
  const resize = useCallback(() => {
    const canvas = canvasRef.current;
    const parent = canvas?.parentElement;
    if (!canvas || !parent) return;
    const { clientWidth: w, clientHeight: h } = parent;
    if (w === 0 || h === 0) return;
    const dpr = window.devicePixelRatio || 1;
    sizeRef.current = { w, h };
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }, []);

  // Size synchronously before the first paint, then track later changes.
  // The layout pass matters on its own: a ResizeObserver's first callback is
  // async, so without it the map's opening frame would be canvas-default-sized.
  useLayoutEffect(() => {
    resize();
    const canvas = canvasRef.current;
    if (!canvas?.parentElement) return;
    const observer = new ResizeObserver(() => {
      resize();
      draw();
    });
    observer.observe(canvas.parentElement);
    return () => observer.disconnect();
  }, [draw, resize]);

  useEffect(draw, [draw]);

  // Center the map when an event is clicked
  useEffect(() => {
    if (!centerOn || !canvasRef.current || !transformRef.current) return;
    const { w, h } = sizeRef.current;
    const t = transformRef.current;
    transformRef.current = {
      ...t,
      ox: w / 2 - centerOn.x * t.scale,
      oy: h / 2 - centerOn.y * t.scale,
    };
    dispatch({ type: "center_done" });
    draw();
  }, [centerOn, dispatch, draw]);

  /** Zoom about a point given in CSS pixels relative to the canvas. */
  const zoomBy = useCallback(
    (factor: number, sx?: number, sy?: number) => {
      if (!transformRef.current) return;
      const { w, h } = sizeRef.current;
      transformRef.current = zoomAt(
        transformRef.current,
        sx ?? w / 2,
        sy ?? h / 2,
        factor,
      );
      draw();
    },
    [draw],
  );

  const fitToGalaxy = useCallback(() => {
    if (!view) return;
    const { w, h } = sizeRef.current;
    transformRef.current = fitGalaxy(view.galaxy.width, view.galaxy.height, w, h);
    draw();
  }, [draw, view]);

  const onWheel = (e: React.WheelEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    zoomBy(factor, e.clientX - rect.left, e.clientY - rect.top);
  };

  /** A completed tap: select, cycle, or drop a waypoint. Canvas CSS pixels. */
  const tapAt = (sx: number, sy: number) => {
    if (!view || !transformRef.current) return;
    const t = transformRef.current;

    const allPlanets = [
      ...view.my_planets,
      ...view.scanned_planets,
      ...(view.known_planets ?? []),
    ];
    const allFleets = [...view.my_fleets, ...view.scanned_fleets];

    if (targetingFleetId != null) {
      // A tap appends a waypoint; snap to a planet if one is under the pointer
      const hit = hitTest(t, sx, sy, allPlanets, [], hitRadius);
      let [wx, wy] = screenToWorld(t, sx, sy);
      if (hit) {
        const planet = allPlanets.find((p) => p.id === hit.id)!;
        wx = planet.x;
        wy = planet.y;
      }
      wx = Math.min(view.galaxy.width, Math.max(0, wx));
      wy = Math.min(view.galaxy.height, Math.max(0, wy));
      dispatch({
        type: "stage_move",
        fleetId: targetingFleetId,
        x: wx,
        y: wy,
        warp: state.targetingWarp,
      });
      return;
    }

    // All objects under the pointer, planets first. Tapping the same spot
    // again cycles to the next object (e.g. planet -> fleet in orbit).
    const within = (x: number, y: number) => {
      const [px, py] = worldToScreen(t, x, y);
      return Math.hypot(px - sx, py - sy) <= hitRadius;
    };
    const candidates = [
      ...allPlanets.filter((p) => within(p.x, p.y)).map((p) => ({ kind: "planet" as const, id: p.id })),
      ...allFleets.filter((f) => within(f.x, f.y)).map((f) => ({ kind: "fleet" as const, id: f.id })),
    ];
    if (candidates.length === 0) {
      dispatch({ type: "select", selection: null });
      return;
    }
    const currentIndex = selection
      ? candidates.findIndex((c) => c.kind === selection.kind && c.id === selection.id)
      : -1;
    const next = candidates[(currentIndex + 1) % candidates.length];
    dispatch({ type: "select", selection: next });
  };

  /** Midpoint and separation of the two live pointers, in client pixels. */
  const pinchGeometry = () => {
    const [a, b] = [...pointersRef.current.values()];
    return {
      dist: Math.hypot(a.x - b.x, a.y - b.y),
      cx: (a.x + b.x) / 2,
      cy: (a.y + b.y) / 2,
    };
  };

  const onPointerDown = (e: React.PointerEvent) => {
    // Mouse: left button only, as before. Touch/pen: any contact.
    if (e.pointerType === "mouse" && e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    pointersRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (pointersRef.current.size === 2) {
      // Second finger down: leave tap/pan mode, start pinching.
      dragRef.current = null;
      pinchRef.current = pinchGeometry();
    } else if (pointersRef.current.size === 1) {
      dragRef.current = { sx: e.clientX, sy: e.clientY, moved: false };
    }
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const pointers = pointersRef.current;
    if (!pointers.has(e.pointerId) || !transformRef.current) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (pointers.size >= 2) {
      const prev = pinchRef.current;
      const now = pinchGeometry();
      pinchRef.current = now;
      if (!prev || prev.dist === 0) return;
      const rect = canvasRef.current!.getBoundingClientRect();
      // Zoom about the midpoint, then follow the midpoint so two fingers pan too.
      let t = zoomAt(
        transformRef.current,
        now.cx - rect.left,
        now.cy - rect.top,
        now.dist / prev.dist,
      );
      t = { ...t, ox: t.ox + (now.cx - prev.cx), oy: t.oy + (now.cy - prev.cy) };
      transformRef.current = t;
      draw();
      return;
    }

    const drag = dragRef.current;
    if (!drag) return;
    const dx = e.clientX - drag.sx;
    const dy = e.clientY - drag.sy;
    if (Math.abs(dx) + Math.abs(dy) > DRAG_SLOP_PX) drag.moved = true;
    if (drag.moved) {
      transformRef.current = {
        ...transformRef.current,
        ox: transformRef.current.ox + dx,
        oy: transformRef.current.oy + dy,
      };
      drag.sx = e.clientX;
      drag.sy = e.clientY;
      draw();
    }
  };

  const onPointerUp = (e: React.PointerEvent) => {
    const pointers = pointersRef.current;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinchRef.current = null;
    // Lifting one of two fingers must not fire a tap, and the remaining
    // finger shouldn't jump the map: wait for it to lift too.
    if (pointers.size > 0) {
      dragRef.current = null;
      return;
    }

    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag || drag.moved || e.type === "pointercancel") return;

    const rect = canvasRef.current!.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;

    // Double-tap zooms in. Not while targeting — there every tap is a waypoint.
    const last = lastTapRef.current;
    const now = Date.now();
    if (
      targetingFleetId == null &&
      last &&
      now - last.t < DOUBLE_TAP_MS &&
      Math.hypot(sx - last.x, sy - last.y) < DOUBLE_TAP_SLOP_PX
    ) {
      lastTapRef.current = null;
      zoomBy(DOUBLE_TAP_ZOOM, sx, sy);
      return;
    }
    lastTapRef.current = { t: now, x: sx, y: sy };

    tapAt(sx, sy);
  };

  return (
    <div
      className="map-container"
      style={{ cursor: targetingFleetId != null ? "crosshair" : "grab" }}
    >
      <canvas
        ref={canvasRef}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      />
      <MapControls
        onZoomIn={() => zoomBy(1.4)}
        onZoomOut={() => zoomBy(1 / 1.4)}
        onFit={fitToGalaxy}
        targeting={targetingFleetId != null}
        onDoneTargeting={() => dispatch({ type: "cancel_targeting" })}
      />
      {targetingFleetId != null && (
        <div className="targeting-hint">
          {coarse
            ? "Tap the map to add waypoints"
            : "Click the map to add waypoints (Esc when done)"}
        </div>
      )}
    </div>
  );
}

function drawCircle(
  ctx: CanvasRenderingContext2D,
  t: Transform,
  x: number,
  y: number,
  radiusLy: number,
  fill: string,
  edge: string,
) {
  const [sx, sy] = worldToScreen(t, x, y);
  ctx.beginPath();
  ctx.arc(sx, sy, radiusLy * t.scale, 0, Math.PI * 2);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.strokeStyle = edge;
  ctx.stroke();
}

function drawLine(
  ctx: CanvasRenderingContext2D,
  t: Transform,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  color: string,
  dashed: boolean,
) {
  const [sx1, sy1] = worldToScreen(t, x1, y1);
  const [sx2, sy2] = worldToScreen(t, x2, y2);
  ctx.strokeStyle = color;
  ctx.setLineDash(dashed ? [5, 4] : []);
  ctx.beginPath();
  ctx.moveTo(sx1, sy1);
  ctx.lineTo(sx2, sy2);
  ctx.stroke();
  ctx.setLineDash([]);
}

function drawPlanet(
  ctx: CanvasRenderingContext2D,
  t: Transform,
  p: PlanetView,
  color: string,
) {
  const [sx, sy] = worldToScreen(t, p.x, p.y);
  const radius = 3 + Math.min(5, Math.sqrt((p.population ?? 0) / 40000));
  ctx.beginPath();
  ctx.arc(sx, sy, radius, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.fill();
  if (t.scale > 2.2) {
    ctx.fillStyle = "#718096";
    ctx.font = "10px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(p.name, sx, sy + radius + 11);
  }
}

function drawFleet(
  ctx: CanvasRenderingContext2D,
  t: Transform,
  f: FleetView,
  color: string,
) {
  const [sx, sy] = worldToScreen(t, f.x, f.y);
  ctx.beginPath();
  ctx.moveTo(sx, sy - 5);
  ctx.lineTo(sx - 4, sy + 4);
  ctx.lineTo(sx + 4, sy + 4);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  ctx.strokeStyle = "#06080f";
  ctx.stroke();
}
