// Research field + budget; edits stage a research order.

import type { PlayerView } from "../api/client";
import { useGameDispatch, useGameState } from "../state/gameStore";

const FIELDS = ["weapons", "propulsion", "construction", "electronics"] as const;

export function ResearchPanel({ view }: { view: PlayerView }) {
  const { stagedOrders } = useGameState();
  const dispatch = useGameDispatch();

  const staged = stagedOrders.find((o) => o.type === "research");
  const field = staged?.type === "research" ? staged.field : view.research_field;
  const budget =
    staged?.type === "research" ? (staged.budget_pct ?? 15) : view.research_budget_pct;

  return (
    <div className="panel">
      <h3>Research</h3>
      <table className="stats">
        <tbody>
          {FIELDS.map((f) => (
            <tr key={f}>
              <td>{f}</td>
              <td>
                level {view.tech_levels[f] ?? 0}
                {f === field && <span className="tag">researching</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="button-row">
        <label>
          Field{" "}
          <select
            value={field}
            onChange={(e) =>
              dispatch({
                type: "stage_research",
                field: e.target.value,
                budgetPct: budget,
              })
            }
          >
            {FIELDS.map((f) => (
              <option key={f} value={f}>{f}</option>
            ))}
          </select>
        </label>
        <label>
          Budget {budget}%
          <input
            type="range"
            min={0}
            max={50}
            value={budget}
            onChange={(e) =>
              dispatch({
                type: "stage_research",
                field,
                budgetPct: Number(e.target.value),
              })
            }
          />
        </label>
      </div>
    </div>
  );
}
