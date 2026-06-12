// World (light-years) <-> screen (pixels) transform with pan & zoom.

export interface Transform {
  scale: number; // pixels per light-year
  ox: number; // screen x of world origin
  oy: number;
}

export function worldToScreen(t: Transform, x: number, y: number): [number, number] {
  return [t.ox + x * t.scale, t.oy + y * t.scale];
}

export function screenToWorld(t: Transform, sx: number, sy: number): [number, number] {
  return [(sx - t.ox) / t.scale, (sy - t.oy) / t.scale];
}

/** Zoom keeping the world point under the cursor fixed. */
export function zoomAt(
  t: Transform,
  sx: number,
  sy: number,
  factor: number,
  minScale = 0.5,
  maxScale = 40,
): Transform {
  const scale = Math.min(maxScale, Math.max(minScale, t.scale * factor));
  const [wx, wy] = screenToWorld(t, sx, sy);
  return { scale, ox: sx - wx * scale, oy: sy - wy * scale };
}

/** Initial transform fitting a galaxy into the canvas with a margin. */
export function fitGalaxy(
  width: number,
  height: number,
  canvasW: number,
  canvasH: number,
  margin = 30,
): Transform {
  const scale = Math.min(
    (canvasW - 2 * margin) / width,
    (canvasH - 2 * margin) / height,
  );
  return {
    scale,
    ox: (canvasW - width * scale) / 2,
    oy: (canvasH - height * scale) / 2,
  };
}

export interface Hit {
  kind: "planet" | "fleet";
  id: number;
  distancePx: number;
}

/** Nearest object within `radiusPx`; planets win ties over fleets. */
export function hitTest(
  t: Transform,
  sx: number,
  sy: number,
  planets: { id: number; x: number; y: number }[],
  fleets: { id: number; x: number; y: number }[],
  radiusPx = 10,
): Hit | null {
  let best: Hit | null = null;
  const consider = (kind: "planet" | "fleet", id: number, x: number, y: number) => {
    const [px, py] = worldToScreen(t, x, y);
    const d = Math.hypot(px - sx, py - sy);
    if (d > radiusPx) return;
    if (
      best === null ||
      d < best.distancePx ||
      (kind === "planet" && best.kind === "fleet" && d <= best.distancePx)
    ) {
      // planets take priority over fleets at equal-ish distance
      if (best && best.kind === "planet" && kind === "fleet" && d >= best.distancePx - 2) {
        return;
      }
      best = { kind, id, distancePx: d };
    }
  };
  for (const f of fleets) consider("fleet", f.id, f.x, f.y);
  for (const p of planets) consider("planet", p.id, p.x, p.y);
  return best;
}
