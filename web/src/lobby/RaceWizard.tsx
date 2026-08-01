// Race wizard: edit a race document against the server's point budget.
// All validation/pricing comes from POST /api/preview-race — never
// re-implemented client-side (same pattern as the ship designer preview).

import { useEffect, useState } from "react";
import { api, type PreviewRaceResponse, type RaceDoc } from "../api/client";

export const DEFAULT_RACE: RaceDoc = {
  name: "Custom Race",
  scanner_bonus: 0,
  ideal_gravity: 50,
  gravity_low: 0,
  gravity_high: 100,
  ideal_temperature: 50,
  temperature_low: 0,
  temperature_high: 100,
  ideal_radiation: 50,
  radiation_low: 0,
  radiation_high: 100,
  immunities: [],
  growth_rate: 0.1,
  colonists_per_resource: 1000,
  colonists_per_factory: 2500,
  factory_output: 1,
  colonists_per_mine: 1000,
  mine_output: 1.0,
  research_cost_multipliers: {},
  prt: "JOAT",
  lrts: [],
};

const AXES = ["gravity", "temperature", "radiation"] as const;
const FIELDS = [
  "energy",
  "weapons",
  "propulsion",
  "construction",
  "electronics",
  "biotechnology",
] as const;
const MULT_OPTIONS = [0.5, 0.75, 1.0, 1.25, 1.5];

function range(from: number, to: number, step: number): number[] {
  const out = [];
  for (let v = from; v <= to; v += step) out.push(v);
  return out;
}

export function RaceWizard({
  race,
  onChange,
}: {
  race: RaceDoc;
  onChange: (race: RaceDoc) => void;
}) {
  const [preview, setPreview] = useState<PreviewRaceResponse | null>(null);

  useEffect(() => {
    const id = setTimeout(() => {
      api.previewRace(race).then(setPreview).catch(() => setPreview(null));
    }, 300);
    return () => clearTimeout(id);
  }, [race]);

  const set = (patch: Partial<RaceDoc>) => onChange({ ...race, ...patch });

  return (
    <div className="race-wizard">
      <div className="form-grid">
        <label>
          Race name{" "}
          <input value={race.name} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label>
          Growth rate{" "}
          <select
            value={Math.round((race.growth_rate ?? 0.1) * 100)}
            onChange={(e) => set({ growth_rate: Number(e.target.value) / 100 })}
          >
            {range(5, 20, 1).map((v) => (
              <option key={v} value={v}>{v}%</option>
            ))}
          </select>
        </label>
      </div>

      <h5>Habitability</h5>
      {AXES.map((axis) => {
        const immune = (race.immunities ?? []).includes(axis);
        const low = race[`${axis}_low`] as number;
        const ideal = race[`ideal_${axis}`] as number;
        const high = race[`${axis}_high`] as number;
        return (
          <div key={axis} className="button-row wrap">
            <span className="hab-axis">{axis}</span>
            <label>
              <input
                type="checkbox"
                checked={immune}
                onChange={() =>
                  set({
                    immunities: immune
                      ? (race.immunities ?? []).filter((a) => a !== axis)
                      : [...(race.immunities ?? []), axis],
                  })
                }
              />{" "}
              immune
            </label>
            {!immune && (
              <>
                <input
                  type="number" min={0} max={100} value={low}
                  title="low edge"
                  onChange={(e) =>
                    set({ [`${axis}_low`]: Number(e.target.value) } as Partial<RaceDoc>)
                  }
                />
                <input
                  type="number" min={0} max={100} value={ideal}
                  title="ideal"
                  onChange={(e) =>
                    set({ [`ideal_${axis}`]: Number(e.target.value) } as Partial<RaceDoc>)
                  }
                />
                <input
                  type="number" min={0} max={100} value={high}
                  title="high edge"
                  onChange={(e) =>
                    set({ [`${axis}_high`]: Number(e.target.value) } as Partial<RaceDoc>)
                  }
                />
              </>
            )}
          </div>
        );
      })}

      <h5>Economy</h5>
      <div className="form-grid">
        <label>
          Colonists / resource{" "}
          <select
            value={race.colonists_per_resource}
            onChange={(e) => set({ colonists_per_resource: Number(e.target.value) })}
          >
            {range(700, 1500, 50).map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Colonists / factory{" "}
          <select
            value={race.colonists_per_factory}
            onChange={(e) => set({ colonists_per_factory: Number(e.target.value) })}
          >
            {range(2000, 3000, 250).map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Factory output{" "}
          <select
            value={race.factory_output}
            onChange={(e) => set({ factory_output: Number(e.target.value) })}
          >
            <option value={1}>1</option>
            <option value={2}>2</option>
          </select>
        </label>
        <label>
          Colonists / mine{" "}
          <select
            value={race.colonists_per_mine}
            onChange={(e) => set({ colonists_per_mine: Number(e.target.value) })}
          >
            {range(800, 1200, 100).map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Mine output{" "}
          <select
            value={race.mine_output}
            onChange={(e) => set({ mine_output: Number(e.target.value) })}
          >
            <option value={0.5}>0.5×</option>
            <option value={1}>1×</option>
            <option value={1.5}>1.5×</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={(race.lrts ?? []).includes("IFE")}
            onChange={(e) =>
              set({ lrts: e.target.checked ? ["IFE"] : [] })
            }
          />{" "}
          Improved Fuel Efficiency (−15% fuel, +1 propulsion)
        </label>
      </div>

      <h5>Research costs</h5>
      <div className="form-grid">
        {FIELDS.map((f) => (
          <label key={f}>
            {f}{" "}
            <select
              value={race.research_cost_multipliers?.[f] ?? 1.0}
              onChange={(e) =>
                set({
                  research_cost_multipliers: {
                    ...race.research_cost_multipliers,
                    [f]: Number(e.target.value),
                  },
                })
              }
            >
              {MULT_OPTIONS.map((m) => (
                <option key={m} value={m}>{m}×</option>
              ))}
            </select>
          </label>
        ))}
      </div>

      {preview && (
        <p className={preview.valid ? "muted" : "error"}>
          {preview.points_remaining} / {preview.point_budget} points left
          {preview.errors.length > 0 && ` — ${preview.errors.join("; ")}`}
        </p>
      )}
    </div>
  );
}
