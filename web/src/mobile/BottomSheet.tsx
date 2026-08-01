// A draggable bottom sheet with three snap points. Dependency-free: pointer
// events for the drag, a CSS transform for the position.
//
// Only the header drags — the body keeps its own scrolling.

import { useRef, useState, type ReactNode } from "react";

export type SheetSnap = "peek" | "half" | "full";

// These two must match the .sheet-half / .sheet-peek transforms in mobile.css:
// CSS drives the animated snaps, these drive the live drag.
/** Fraction of the sheet's height hidden below the viewport at "half". */
const HALF_HIDDEN = 0.45;
/** Pixels of sheet left visible at "peek" — the grip row. */
const PEEK_VISIBLE_PX = 64;
/** Past this drag speed (px/ms) the flick direction wins over proximity. */
const FLICK_VELOCITY = 0.5;

function snapOffsets(height: number): Record<SheetSnap, number> {
  return {
    full: 0,
    half: height * HALF_HIDDEN,
    peek: Math.max(0, height - PEEK_VISIBLE_PX),
  };
}

const ORDER: SheetSnap[] = ["full", "half", "peek"];

export function BottomSheet({
  snap,
  onSnapChange,
  header,
  children,
}: {
  snap: SheetSnap;
  onSnapChange: (snap: SheetSnap) => void;
  header: ReactNode;
  children: ReactNode;
}) {
  const sheetRef = useRef<HTMLDivElement>(null);
  // The live drag lives in the ref, not in state: a flick can start and end
  // within one frame, and `offset` must be current when the finger lifts.
  const dragRef = useRef<{
    startY: number;
    startOffset: number;
    offset: number;
    lastY: number;
    lastT: number;
    velocity: number;
    height: number;
    moved: boolean;
  } | null>(null);
  // A drag ends with a synthetic click on the grip; don't let it also toggle.
  const suppressClickRef = useRef(false);
  // Mirrors dragRef.offset purely so the transform re-renders while dragging.
  const [dragOffset, setDragOffset] = useState<number | null>(null);

  const onPointerDown = (e: React.PointerEvent) => {
    const el = sheetRef.current;
    if (!el) return;
    const height = el.getBoundingClientRect().height;
    const offset = snapOffsets(height)[snap];
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      startY: e.clientY,
      startOffset: offset,
      offset,
      lastY: e.clientY,
      lastT: performance.now(),
      velocity: 0,
      height,
      moved: false,
    };
    setDragOffset(offset);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const drag = dragRef.current;
    if (!drag) return;
    if (Math.abs(e.clientY - drag.startY) > 6) drag.moved = true;
    const now = performance.now();
    const dt = now - drag.lastT;
    if (dt > 0) drag.velocity = (e.clientY - drag.lastY) / dt;
    drag.lastY = e.clientY;
    drag.lastT = now;
    const offsets = snapOffsets(drag.height);
    const raw = drag.startOffset + (e.clientY - drag.startY);
    drag.offset = Math.min(offsets.peek, Math.max(offsets.full, raw));
    setDragOffset(drag.offset);
  };

  const onPointerUp = () => {
    const drag = dragRef.current;
    dragRef.current = null;
    suppressClickRef.current = drag?.moved ?? false;
    setDragOffset(null);
    if (!drag || !drag.moved) return;

    const offsets = snapOffsets(drag.height);
    let target: SheetSnap;
    if (Math.abs(drag.velocity) > FLICK_VELOCITY) {
      // A deliberate flick moves one step in the direction of travel.
      const i = ORDER.indexOf(snap);
      const step = drag.velocity > 0 ? 1 : -1;
      target = ORDER[Math.min(ORDER.length - 1, Math.max(0, i + step))];
    } else {
      target = ORDER.reduce((best, s) =>
        Math.abs(offsets[s] - drag.offset) < Math.abs(offsets[best] - drag.offset)
          ? s
          : best,
      );
    }
    onSnapChange(target);
  };

  // --sheet-hidden keeps the body's scroll area matched to the visible part
  // of the sheet (see mobile.css); during a drag it has to follow the finger.
  const style =
    dragOffset !== null
      ? ({
          transform: `translateY(${dragOffset}px)`,
          transition: "none",
          "--sheet-hidden": `${dragOffset}px`,
        } as React.CSSProperties)
      : undefined;

  return (
    <div
      ref={sheetRef}
      className={`sheet sheet-${snap}${dragOffset !== null ? " dragging" : ""}`}
      style={style}
    >
      <div
        className="sheet-grip"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onClick={() => {
          if (suppressClickRef.current) {
            suppressClickRef.current = false;
            return;
          }
          onSnapChange(snap === "peek" ? "half" : "peek");
        }}
        role="button"
        tabIndex={0}
        aria-label={snap === "peek" ? "Expand panel" : "Collapse panel"}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onSnapChange(snap === "peek" ? "half" : "peek");
          }
        }}
      >
        <span className="sheet-handle" />
        <div className="sheet-title">{header}</div>
      </div>
      <div className="sheet-body">{children}</div>
    </div>
  );
}
