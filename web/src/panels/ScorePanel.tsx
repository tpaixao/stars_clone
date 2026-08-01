// Public score graph + the game's win conditions. Scores are open
// information: everyone sees everyone's, which is what makes the
// "exceed second place" condition playable.

import type { PlayerView } from "../api/client";

const COLORS = ["#4ea1ff", "#ff6b6b", "#ffd166", "#06d6a0", "#c77dff", "#f78c6b"];

function conditionLabels(view: PlayerView): string[] {
  const c = view.victory_conditions;
  if (!c) return [];
  const labels: string[] = [];
  if (c.planet_fraction_enabled)
    labels.push(`own ${Math.round(c.planet_fraction * 100)}% of planets`);
  if (c.tech_enabled)
    labels.push(`tech ${c.tech_level} in ${c.tech_fields} fields`);
  if (c.score_enabled) labels.push(`score ${c.score.toLocaleString()}`);
  if (c.exceed_second_enabled)
    labels.push(
      `beat 2nd place by ${Math.round(c.exceed_second_fraction * 100)}%`,
    );
  if (c.capital_ships_enabled) labels.push(`${c.capital_ships} warships`);
  return labels;
}

export function ScorePanel({ view }: { view: PlayerView }) {
  const history = view.score_history ?? [];
  const players = view.players ?? [];
  if (players.length === 0) return null;

  const latest = history[history.length - 1];
  const latestById = new Map(
    (latest?.entries ?? []).map((e) => [e.player_id, e] as const),
  );
  const ranked = [...players].sort(
    (a, b) =>
      (latestById.get(b.id)?.score ?? 0) - (latestById.get(a.id)?.score ?? 0),
  );
  const colorFor = (playerId: number) =>
    COLORS[players.findIndex((p) => p.id === playerId) % COLORS.length];

  // Sparkline geometry: one polyline per player over the whole history.
  const width = 260;
  const height = 70;
  const maxScore = Math.max(
    1,
    ...history.flatMap((s) => s.entries.map((e) => e.score)),
  );
  const points = (playerId: number) =>
    history
      .map((snapshot, i) => {
        const score =
          snapshot.entries.find((e) => e.player_id === playerId)?.score ?? 0;
        const x =
          history.length > 1 ? (i / (history.length - 1)) * width : width / 2;
        const y = height - (score / maxScore) * height;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");

  const conditions = conditionLabels(view);

  return (
    <div className="panel">
      <h3>Scores</h3>
      {history.length > 1 && (
        <svg
          className="score-graph"
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
        >
          {players.map((p) => (
            <polyline
              key={p.id}
              points={points(p.id)}
              fill="none"
              stroke={colorFor(p.id)}
              strokeWidth={1.5}
            />
          ))}
        </svg>
      )}
      <table className="stats">
        <tbody>
          {ranked.map((p) => {
            const entry = latestById.get(p.id);
            return (
              <tr key={p.id}>
                <td>
                  <span
                    className="score-key"
                    style={{ background: colorFor(p.id) }}
                  />
                  {p.name}
                  {p.id === view.player_id ? " (you)" : ""}
                  {p.eliminated ? " — eliminated" : ""}
                </td>
                <td>
                  {(entry?.score ?? 0).toLocaleString()}
                  {entry && (
                    <span className="muted">
                      {" "}
                      · {entry.planets}p · {entry.capital_ships}w
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {conditions.length > 0 && (
        <p className="muted">
          Win by {view.victory_conditions?.conditions_needed ?? 1} of:{" "}
          {conditions.join("; ")}. Nothing counts before turn{" "}
          {view.victory_conditions?.min_turns ?? 0}.
        </p>
      )}
    </div>
  );
}
