// Victory-conditions editor for the create-game form.
//
// The engine's table is a set of independently switchable conditions plus
// "how many of them you must hold at once" and a grace period. Defaults
// mirror models/victory.py: own 60% of the planets, nothing counts before
// turn 30, and being the last empire standing always wins regardless.

import type { VictoryConditions } from "../api/client";

export const DEFAULT_VICTORY: VictoryConditions = {
  planet_fraction: 0.6,
  planet_fraction_enabled: true,
  tech_level: 22,
  tech_fields: 4,
  tech_enabled: false,
  score: 11000,
  score_enabled: false,
  exceed_second_fraction: 0.2,
  exceed_second_enabled: false,
  capital_ships: 100,
  capital_ships_enabled: false,
  conditions_needed: 1,
  min_turns: 30,
};

export function enabledCount(v: VictoryConditions): number {
  return [
    v.planet_fraction_enabled,
    v.tech_enabled,
    v.score_enabled,
    v.exceed_second_enabled,
    v.capital_ships_enabled,
  ].filter(Boolean).length;
}

export function VictorySetup({
  conditions,
  onChange,
}: {
  conditions: VictoryConditions;
  onChange: (v: VictoryConditions) => void;
}) {
  const set = (patch: Partial<VictoryConditions>) =>
    onChange({ ...conditions, ...patch });

  const enabled = enabledCount(conditions);

  // A condition row: its checkbox plus whatever numbers it needs.
  const row = (
    key: keyof VictoryConditions,
    label: string,
    detail: React.ReactNode,
  ) => (
    <div className="victory-row">
      <label>
        <input
          type="checkbox"
          checked={Boolean(conditions[key])}
          onChange={(e) => set({ [key]: e.target.checked } as Partial<VictoryConditions>)}
        />{" "}
        {label}
      </label>
      <span className={conditions[key] ? "" : "muted"}>{detail}</span>
    </div>
  );

  return (
    <div className="race-wizard">
      <h5>Victory conditions</h5>

      {row(
        "planet_fraction_enabled",
        "Own a share of the galaxy",
        <>
          <input
            type="number"
            min={10}
            max={100}
            step={5}
            value={Math.round(conditions.planet_fraction * 100)}
            disabled={!conditions.planet_fraction_enabled}
            onChange={(e) =>
              set({ planet_fraction: Number(e.target.value) / 100 })
            }
          />{" "}
          % of all planets
        </>,
      )}

      {row(
        "tech_enabled",
        "Reach a tech level",
        <>
          level{" "}
          <input
            type="number"
            min={1}
            max={26}
            value={conditions.tech_level}
            disabled={!conditions.tech_enabled}
            onChange={(e) => set({ tech_level: Number(e.target.value) })}
          />{" "}
          in{" "}
          <input
            type="number"
            min={1}
            max={6}
            value={conditions.tech_fields}
            disabled={!conditions.tech_enabled}
            onChange={(e) => set({ tech_fields: Number(e.target.value) })}
          />{" "}
          fields
        </>,
      )}

      {row(
        "score_enabled",
        "Hold a score",
        <>
          <input
            type="number"
            min={100}
            step={500}
            value={conditions.score}
            disabled={!conditions.score_enabled}
            onChange={(e) => set({ score: Number(e.target.value) })}
          />{" "}
          points
        </>,
      )}

      {row(
        "exceed_second_enabled",
        "Outscore second place",
        <>
          by{" "}
          <input
            type="number"
            min={5}
            max={200}
            step={5}
            value={Math.round(conditions.exceed_second_fraction * 100)}
            disabled={!conditions.exceed_second_enabled}
            onChange={(e) =>
              set({ exceed_second_fraction: Number(e.target.value) / 100 })
            }
          />{" "}
          %
        </>,
      )}

      {row(
        "capital_ships_enabled",
        "Command a fleet",
        <>
          <input
            type="number"
            min={1}
            step={10}
            value={conditions.capital_ships}
            disabled={!conditions.capital_ships_enabled}
            onChange={(e) => set({ capital_ships: Number(e.target.value) })}
          />{" "}
          armed ships
        </>,
      )}

      <div className="form-grid" style={{ marginTop: 10 }}>
        <label>
          Conditions needed{" "}
          <input
            type="number"
            min={1}
            max={Math.max(1, enabled)}
            value={conditions.conditions_needed}
            onChange={(e) =>
              set({ conditions_needed: Number(e.target.value) })
            }
          />
        </label>
        <label>
          No wins before turn{" "}
          <input
            type="number"
            min={0}
            step={5}
            value={conditions.min_turns}
            onChange={(e) => set({ min_turns: Number(e.target.value) })}
          />
        </label>
      </div>

      {enabled === 0 && (
        <p className="error">
          Pick at least one condition, or the only way to win is to
          eliminate everyone else.
        </p>
      )}
      {conditions.conditions_needed > enabled && enabled > 0 && (
        <p className="error">
          Needing {conditions.conditions_needed} of {enabled} enabled
          condition{enabled === 1 ? "" : "s"} is unwinnable.
        </p>
      )}
      <p className="muted">
        Being the last empire standing always wins, whatever the table says
        and however early it happens.
      </p>
    </div>
  );
}
