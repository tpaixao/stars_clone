// Tech tree: per-field level, progress toward the next level, ETA, and
// upcoming unlocks (derived from hull + component tech requirements).
// Field/budget edits stage a research order.

import type { PlayerView } from "../api/client";
import { useGameDispatch, useGameState } from "../state/gameStore";

const FIELDS = [
  "energy",
  "weapons",
  "propulsion",
  "construction",
  "electronics",
  "biotechnology",
] as const;
type Field = (typeof FIELDS)[number];

interface Unlockable {
  name: string;
  tech_requirements: Record<string, number>;
}

/** field -> sorted [level, unlocks at that level] for future levels */
function upcomingUnlocks(view: PlayerView): Map<Field, [number, Unlockable[]][]> {
  const items: Unlockable[] = [
    ...(view.hulls ?? []).map((h) => ({ ...h, name: `${h.name} hull` })),
    ...(view.components ?? []),
  ];
  const result = new Map<Field, [number, Unlockable[]][]>();
  for (const field of FIELDS) {
    const current = view.tech_levels[field] ?? 0;
    const byLevel = new Map<number, Unlockable[]>();
    for (const item of items) {
      const required = item.tech_requirements[field];
      if (required == null || required <= current) continue;
      byLevel.set(required, [...(byLevel.get(required) ?? []), item]);
    }
    result.set(
      field,
      [...byLevel.entries()].sort((a, b) => a[0] - b[0]),
    );
  }
  return result;
}

export function ResearchPanel({ view }: { view: PlayerView }) {
  const { stagedOrders } = useGameState();
  const dispatch = useGameDispatch();

  const staged = stagedOrders.find((o) => o.type === "research");
  const field = staged?.type === "research" ? staged.field : view.research_field;
  const budget =
    staged?.type === "research" ? (staged.budget_pct ?? 15) : view.research_budget_pct;

  const perTurn = view.research_per_turn ?? 0;
  const unlocks = upcomingUnlocks(view);

  return (
    <div className="panel">
      <h3>Research</h3>
      <p className="muted">
        Output: {perTurn} resources/turn at {budget}% budget
      </p>

      {FIELDS.map((f) => {
        const level = view.tech_levels[f] ?? 0;
        const progress = view.research_progress[f] ?? 0;
        const nextCost = view.research_next_cost?.[f] ?? 0;
        const remaining = Math.max(0, nextCost - progress);
        const eta =
          f === field && perTurn > 0 ? Math.ceil(remaining / perTurn) : null;
        const fieldUnlocks = unlocks.get(f) ?? [];

        return (
          <div key={f} className="tech-field">
            <div className="tech-header">
              <span>
                {f} <strong>{level}</strong>
                {f === field && <span className="tag">researching</span>}
              </span>
              <span className="muted">
                {progress}/{nextCost}
                {eta != null && ` · ~${eta} turn${eta === 1 ? "" : "s"}`}
              </span>
            </div>
            <div className="tech-bar">
              <div
                className="tech-bar-fill"
                style={{ width: `${nextCost > 0 ? Math.min(100, (100 * progress) / nextCost) : 0}%` }}
              />
            </div>
            {fieldUnlocks.length > 0 && (
              <div className="tech-unlocks muted">
                {fieldUnlocks.map(([lvl, designs]) => (
                  <div key={lvl}>
                    lvl {lvl}: {designs.map((d) => d.name).join(", ")}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}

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
        <label className="research-budget">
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
