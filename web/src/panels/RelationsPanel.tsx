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
    </div>
  );
}
