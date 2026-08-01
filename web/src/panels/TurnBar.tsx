// Top bar: game/turn status, staged order count, submit button.

import { useEffect, useRef, useState } from "react";
import { api, type Session } from "../api/client";
import { useIsMobile } from "../mobile/useIsMobile";
import { useGameDispatch, useGameState } from "../state/gameStore";

export function TurnBar({
  session,
  onLeave,
  onOpenDesigner,
}: {
  session: Session;
  onLeave: () => void;
  onOpenDesigner: () => void;
}) {
  const { view, meta, stagedOrders, submitted, error } = useGameState();
  const dispatch = useGameDispatch();
  const isMobile = useIsMobile();
  const [submitting, setSubmitting] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  // Close the overflow menu on any tap outside it.
  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: PointerEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenuOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [menuOpen]);

  if (!view) return null;

  const finished = view.game_status === "finished";
  const winnerName =
    finished && meta
      ? meta.players.find((p) => p.player_id === view.winner_id)?.name
      : null;
  const waitingFor = meta?.players.filter((p) => !p.submitted && !p.is_ai) ?? [];

  const submit = async () => {
    setSubmitting(true);
    dispatch({ type: "error", message: null });
    try {
      await api.submitOrders(session, {
        turn: view.turn,
        orders: stagedOrders,
      });
      dispatch({ type: "mark_submitted" });
    } catch (e) {
      dispatch({ type: "error", message: e instanceof Error ? e.message : String(e) });
    } finally {
      setSubmitting(false);
    }
  };

  const status = finished ? (
    <span className="tag victory">
      {view.winner_id === view.player_id ? "You won! 🏆" : `${winnerName ?? "Someone"} won`}
    </span>
  ) : submitted ? (
    <span className="muted">
      Submitted — waiting for{" "}
      {waitingFor.length > 0
        ? waitingFor.map((p) => p.name).join(", ")
        : "turn processing"}
      …
    </span>
  ) : (
    <button className="primary" disabled={submitting} onClick={submit}>
      {isMobile
        ? `Submit (${stagedOrders.length})`
        : `Submit turn (${stagedOrders.length} order${stagedOrders.length === 1 ? "" : "s"})`}
    </button>
  );

  // On a phone the two secondary actions move into an overflow menu so the
  // row can't outgrow the viewport; status text wraps onto a second line.
  if (isMobile) {
    return (
      <header className="turn-bar turn-bar-mobile">
        <div className="turn-bar-row">
          <span className="title">{meta?.name ?? "Stars!"}</span>
          <span className="turn-number">T{view.turn}</span>
          <span className="spacer" />
          {status}
          <div className="turn-menu" ref={menuRef}>
            <button
              aria-label="More actions"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((o) => !o)}
            >
              ⋯
            </button>
            {menuOpen && (
              <div className="turn-menu-items">
                <button
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenDesigner();
                  }}
                >
                  Ship Designer
                </button>
                <button
                  onClick={() => {
                    setMenuOpen(false);
                    onLeave();
                  }}
                >
                  Leave game
                </button>
              </div>
            )}
          </div>
        </div>
        {error && <span className="error">{error}</span>}
      </header>
    );
  }

  return (
    <header className="turn-bar">
      <span className="title">{meta?.name ?? "Stars!"}</span>
      <span>Turn {view.turn}</span>
      {status}
      {error && <span className="error">{error}</span>}
      <span className="spacer" />
      <button onClick={onOpenDesigner}>Ship Designer</button>
      <button onClick={onLeave}>Leave game</button>
    </header>
  );
}
