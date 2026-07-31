// Turn events + last turn's order results. Clicking an event with a
// location centers the map there. Combat-related events get their own
// "Battle reports" section so fights don't drown in routine messages.

import type { EventView, PlayerView } from "../api/client";
import { useGameDispatch } from "../state/gameStore";

const BATTLE_KINDS = new Set([
  "combat",
  "bombardment",
  "mine_strike",
  "elimination",
]);

export function MessagesPanel({ view }: { view: PlayerView }) {
  const dispatch = useGameDispatch();
  const failures = (view.order_results ?? []).filter((r) => !r.success);
  const battles = view.events.filter((e) => BATTLE_KINDS.has(e.kind));
  const others = view.events.filter((e) => !BATTLE_KINDS.has(e.kind));

  const eventItem = (e: EventView, key: string) => (
    <li
      key={key}
      className={e.x != null ? "clickable" : ""}
      onClick={() => {
        if (e.x != null && e.y != null) {
          dispatch({ type: "center_on", x: e.x, y: e.y });
        }
      }}
    >
      {e.text}
    </li>
  );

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
      {battles.length > 0 && (
        <>
          <h4>⚔ Battle reports</h4>
          <ul className="events battles">
            {battles.map((e, i) => eventItem(e, `b${i}`))}
          </ul>
        </>
      )}
      {view.events.length === 0 && failures.length === 0 && (
        <p className="muted">Nothing to report.</p>
      )}
      <ul className="events">
        {others.map((e, i) => eventItem(e, `e${i}`))}
      </ul>
    </div>
  );
}
