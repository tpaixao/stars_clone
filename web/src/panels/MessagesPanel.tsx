// Turn events + last turn's order results. Clicking an event with a
// location centers the map there.

import type { PlayerView } from "../api/client";
import { useGameDispatch } from "../state/gameStore";

export function MessagesPanel({ view }: { view: PlayerView }) {
  const dispatch = useGameDispatch();
  const failures = (view.order_results ?? []).filter((r) => !r.success);

  return (
    <div className="panel messages">
      <h3>Messages — turn {view.turn}</h3>
      {failures.length > 0 && (
        <ul className="events errors">
          {failures.map((r, i) => (
            <li key={`f${i}`}>⚠ {r.message}</li>
          ))}
        </ul>
      )}
      {view.events.length === 0 && failures.length === 0 && (
        <p className="muted">Nothing to report.</p>
      )}
      <ul className="events">
        {view.events.map((e, i) => (
          <li
            key={i}
            className={e.x != null ? "clickable" : ""}
            onClick={() => {
              if (e.x != null && e.y != null) {
                dispatch({ type: "center_on", x: e.x, y: e.y });
              }
            }}
          >
            {e.text}
          </li>
        ))}
      </ul>
    </div>
  );
}
