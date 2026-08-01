// Diplomatic stances toward the other players. Default is enemy; setting
// "friend" makes your minefields safe for them and opens your stargates.

import type { PlayerView, RelationStance } from "../api/client";
import { useGameDispatch, useGameState } from "../state/gameStore";

export function RelationsPanel({ view }: { view: PlayerView }) {
  const { stagedOrders } = useGameState();
  const dispatch = useGameDispatch();

  const others = (view.players ?? []).filter((p) => p.id !== view.player_id);
  if (others.length === 0) return null;

  const stanceFor = (playerId: number): RelationStance => {
    const staged = stagedOrders.find(
      (o) => o.type === "relation" && o.player_id === playerId,
    );
    if (staged?.type === "relation") return staged.stance as RelationStance;
    return ((view.relations ?? {})[String(playerId)] ?? "enemy") as RelationStance;
  };

  return (
    <div className="panel">
      <h3>Relations</h3>
      <table className="stats">
        <tbody>
          {others.map((p) => (
            <tr key={p.id}>
              <td>
                {p.name}
                {p.eliminated ? " (eliminated)" : ""}
              </td>
              <td>
                <select
                  value={stanceFor(p.id)}
                  disabled={p.eliminated}
                  onChange={(e) =>
                    dispatch({
                      type: "stage_relation",
                      playerId: p.id,
                      stance: e.target.value as RelationStance,
                    })
                  }
                >
                  <option value="enemy">Enemy</option>
                  <option value="neutral">Neutral</option>
                  <option value="friend">Friend</option>
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">
        Battles happen when either side counts the other an enemy. Friends
        cross your minefields safely and may use your stargates.
      </p>
      {view.race?.prt === "SD" && (view.minefields ?? []).some(
        (m) => m.owner_id === view.player_id && m.kind === "standard",
      ) && (
        <>
          <h4>Space Demolition</h4>
          <button
            disabled={stagedOrders.some((o) => o.type === "detonate_minefields")}
            onClick={() => dispatch({ type: "stage_detonate" })}
          >
            {stagedOrders.some((o) => o.type === "detonate_minefields")
              ? "✓ Detonation staged"
              : "Detonate my minefields"}
          </button>
          <p className="muted">
            Blows every standard field you own. The mines cannot tell friend
            from foe — your own fleets inside them take the blast too.
          </p>
        </>
      )}
    </div>
  );
}
