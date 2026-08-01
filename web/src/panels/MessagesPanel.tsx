// Turn events + last turn's order results. Clicking an event with a
// location centers the map there. Combat-related events get their own
// "Battle reports" section so fights don't drown in routine messages;
// battles the player fought in expand into a round-by-round log.

import type { BattleView, EventView, PlayerView } from "../api/client";
import { useGameDispatch } from "../state/gameStore";

const BATTLE_KINDS = new Set([
  "combat",
  "bombardment",
  "invasion",
  "mine_strike",
  "mine_detonation",
  "mine_sweep",
  "elimination",
]);

function BattleReport({ battle, view }: { battle: BattleView; view: PlayerView }) {
  const dispatch = useGameDispatch();
  const playerNames = new Map(
    (view.players ?? []).map((p) => [p.id, p.name] as const),
  );
  const tokens = new Map(
    (battle.tokens ?? []).map((t) => [t.token_id, t] as const),
  );
  const tokenLabel = (id: number | null | undefined) => {
    const t = id != null ? tokens.get(id) : undefined;
    if (!t) return "?";
    return `${t.design_name} (${playerNames.get(t.owner_id) ?? `player ${t.owner_id}`})`;
  };
  const planet = battle.planet_id != null
    ? [...view.my_planets, ...view.scanned_planets, ...(view.known_planets ?? [])].find(
        (p) => p.id === battle.planet_id,
      )
    : undefined;
  const where = planet
    ? `over ${planet.name}`
    : `at (${battle.x.toFixed(0)}, ${battle.y.toFixed(0)})`;

  return (
    <details className="battle-report">
      <summary
        className="clickable"
        onClick={() => dispatch({ type: "center_on", x: battle.x, y: battle.y })}
      >
        Battle {where}
      </summary>
      <table className="stats">
        <tbody>
          {(battle.tokens ?? []).map((t) => (
            <tr key={t.token_id}>
              <td>{playerNames.get(t.owner_id) ?? `player ${t.owner_id}`}</td>
              <td>
                {t.count_start}× {t.design_name}
                {t.is_starbase ? " (starbase)" : ""} → {t.count_end}
                {t.fled ? " (fled)" : t.count_end === 0 ? " (destroyed)" : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ol className="battle-rounds">
        {(battle.rounds ?? [])
          .filter((r) => (r.actions ?? []).length > 0)
          .map((r) => (
            <li key={r.round}>
              <span className="muted">
                Round {r.round} (range {r.range}):
              </span>
              <ul>
                {(r.actions ?? []).map((a, i) =>
                  a.kind === "flee" ? (
                    <li key={i}>{tokenLabel(a.token_id)} disengaged and fled.</li>
                  ) : (
                    <li key={i}>
                      {tokenLabel(a.token_id)} fired {a.weapon}s at{" "}
                      {tokenLabel(a.target_id)}:{" "}
                      {a.damage_shields > 0 && `${a.damage_shields} to shields`}
                      {a.damage_shields > 0 && a.damage_armor > 0 && ", "}
                      {a.damage_armor > 0 && `${a.damage_armor} to armor`}
                      {a.damage_shields === 0 && a.damage_armor === 0 && "no damage"}
                      {a.ships_destroyed > 0 &&
                        ` — ${a.ships_destroyed} destroyed`}
                    </li>
                  ),
                )}
              </ul>
            </li>
          ))}
      </ol>
    </details>
  );
}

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
      {(battles.length > 0 || (view.battles ?? []).length > 0) && (
        <>
          <h4>⚔ Battle reports</h4>
          {(view.battles ?? []).map((b) => (
            <BattleReport key={b.id} battle={b} view={view} />
          ))}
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
