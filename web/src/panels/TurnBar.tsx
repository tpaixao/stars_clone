// Top bar: game/turn status, staged order count, submit button.

import { useState } from "react";
import { api, type Session } from "../api/client";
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
  const [submitting, setSubmitting] = useState(false);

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

  return (
    <header className="turn-bar">
      <span className="title">{meta?.name ?? "Stars!"}</span>
      <span>Turn {view.turn}</span>
      {finished ? (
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
          Submit turn ({stagedOrders.length} order{stagedOrders.length === 1 ? "" : "s"})
        </button>
      )}
      {error && <span className="error">{error}</span>}
      <span className="spacer" />
      <button onClick={onOpenDesigner}>Ship Designer</button>
      <button onClick={onLeave}>Leave game</button>
    </header>
  );
}
