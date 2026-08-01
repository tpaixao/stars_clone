// Planet detail + production queue editor.
// Edits stage a whole-queue SetProduction order.

import { useMemo, useState } from "react";
import type { PlanetView, ProductionItem } from "../api/client";
import { useGameDispatch, useGameState } from "../state/gameStore";

// A packet lands intact only if the target's own driver is rated as fast;
// otherwise it cracks the planet open. Mirrors rules.PACKET_MIN_MASS.
const PACKET_MIN_MASS = 10;

function PacketLauncher({ planet }: { planet: PlanetView }) {
  const { view, stagedOrders } = useGameState();
  const dispatch = useGameDispatch();
  const [targetId, setTargetId] = useState<number | null>(null);
  const [amount, setAmount] = useState(100);

  if (!view) return null;
  const targets = [...view.my_planets, ...view.scanned_planets].filter(
    (p) => p.id !== planet.id,
  );
  if (targets.length === 0) return null;
  const target = targetId ?? targets[0].id;
  const staged = stagedOrders.find(
    (o) => o.type === "send_packet" && o.planet_id === planet.id,
  );
  const available = planet.surface_ironium ?? 0;

  return (
    <>
      <h4>Mass driver</h4>
      <div className="button-row wrap">
        <select
          value={target}
          onChange={(e) => setTargetId(Number(e.target.value))}
        >
          {targets.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
              {p.has_mass_driver ? " (has driver)" : ""}
            </option>
          ))}
        </select>
        <input
          type="number"
          min={PACKET_MIN_MASS}
          step={10}
          value={amount}
          onChange={(e) => setAmount(Number(e.target.value))}
          title="kT of ironium to throw"
        />
        <button
          disabled={amount < PACKET_MIN_MASS || amount > available}
          onClick={() =>
            dispatch({
              type: "stage_send_packet",
              planetId: planet.id,
              targetPlanetId: target,
              ironium: amount,
              boranium: 0,
              germanium: 0,
            })
          }
        >
          {staged ? "✓ Packet staged" : "Throw packet"}
        </button>
      </div>
      <p className="muted">
        A target without a driver of matching speed takes the packet as a
        meteor strike. {available} kT ironium on the surface.
      </p>
    </>
  );
}

export function PlanetPanel({ planet }: { planet: PlanetView }) {
  const { view, stagedOrders } = useGameState();
  const dispatch = useGameDispatch();
  const mine = view != null && planet.owner_id === view.player_id;

  // The staged queue wins over the server-side queue for display
  const queue: ProductionItem[] = useMemo(() => {
    const staged = stagedOrders.find(
      (o) => o.type === "production" && o.planet_id === planet.id,
    );
    if (staged && staged.type === "production") return staged.items;
    return planet.production_queue ?? [];
  }, [stagedOrders, planet]);

  const setQueue = (items: ProductionItem[]) =>
    dispatch({ type: "stage_production", planetId: planet.id, items });

  const addItem = (item_type: ProductionItem["item_type"], design_id?: number) => {
    const last = queue[queue.length - 1];
    if (
      last &&
      last.item_type === item_type &&
      (last.design_id ?? null) === (design_id ?? null)
    ) {
      // bump quantity instead of appending a duplicate row
      setQueue(
        queue.map((q, i) =>
          i === queue.length - 1 ? { ...q, quantity: (q.quantity ?? 1) + 1 } : q,
        ),
      );
    } else {
      setQueue([
        ...queue,
        { item_type, quantity: 1, design_id: design_id ?? null, progress: 0, minerals_paid: false },
      ]);
    }
  };

  const removeItem = (index: number) =>
    setQueue(queue.filter((_, i) => i !== index));

  const starbaseHullIds = new Set(
    (view?.hulls ?? []).filter((h) => h.is_starbase).map((h) => h.id),
  );
  const buildableShips =
    view?.ship_designs.filter(
      (d) => d.available && !starbaseHullIds.has(d.hull_id ?? -1),
    ) ?? [];
  const buildableStarbases =
    view?.ship_designs.filter(
      (d) =>
        d.available &&
        starbaseHullIds.has(d.hull_id ?? -1) &&
        d.id !== planet.starbase?.design_id,
    ) ?? [];
  const starbaseDesign = view?.ship_designs.find(
    (d) => d.id === planet.starbase?.design_id,
  );
  const hasDock = planet.starbase != null;

  const fleetsInOrbit =
    view?.my_fleets.filter(
      (f) => Math.hypot(f.x - planet.x, f.y - planet.y) <= 0.1,
    ) ?? [];

  // Terraforming: an axis is offered when its paired tech (or the TT
  // trait) unlocks it and the planet is off this race's ideal.
  // Mirrors rules.TERRAFORM_PAIRED_FIELD — keep in sync.
  const TERRAFORM_PAIRED: Record<string, string> = {
    gravity: "propulsion",
    temperature: "energy",
    radiation: "weapons",
  };
  const race = view?.race;
  const tech = view?.tech_levels ?? {};
  const hasTT = (race?.lrts ?? []).includes("TT");
  const terraformAxes = (["gravity", "temperature", "radiation"] as const).filter(
    (axis) => {
      if (!mine || race == null) return false;
      if ((race.immunities ?? []).includes(axis)) return false;
      const unlocked =
        hasTT ||
        ((tech["biotechnology"] ?? 0) > 0 &&
          (tech[TERRAFORM_PAIRED[axis]] ?? 0) > 0);
      const idealKey = `ideal_${axis}` as "ideal_gravity" | "ideal_temperature" | "ideal_radiation";
      return unlocked && planet[axis] !== race[idealKey];
    },
  );

  return (
    <div className="panel">
      <h3>
        {planet.name}
        {mine && <span className="tag">yours</span>}
        {!mine && planet.owner_id != null && <span className="tag enemy">enemy</span>}
      </h3>
      {planet.detail === "surface" && (
        <p className="muted">
          Scanned from afar — a penetrating scanner in range would reveal
          what is built here.
        </p>
      )}
      {planet.detail === "survey" && (
        <p className="muted">
          Out of scanner range: last survey data only.
        </p>
      )}
      <table className="stats">
        <tbody>
          <tr><td>Habitability</td><td>{planet.hab}%</td></tr>
          <tr><td>Population</td><td>{planet.population?.toLocaleString()}</td></tr>
          <tr>
            <td>Environment</td>
            <td>g {planet.gravity} / t {planet.temperature} / r {planet.radiation}</td>
          </tr>
          <tr>
            <td>Mineral conc.</td>
            <td>Fe {planet.ironium} · Bo {planet.boranium} · Ge {planet.germanium}</td>
          </tr>
          {mine && (
            <>
              <tr>
                <td>Surface</td>
                <td>
                  Fe {planet.surface_ironium} · Bo {planet.surface_boranium} · Ge{" "}
                  {planet.surface_germanium}
                </td>
              </tr>
              <tr>
                <td>Mining /turn</td>
                <td>
                  Fe +{planet.mining_per_turn?.ironium ?? 0} · Bo +
                  {planet.mining_per_turn?.boranium ?? 0} · Ge +
                  {planet.mining_per_turn?.germanium ?? 0}
                </td>
              </tr>
              <tr>
                <td>Resources /turn</td>
                <td>{planet.resources_per_turn ?? 0}</td>
              </tr>
              <tr>
                <td>Infrastructure</td>
                <td>
                  {planet.mines} mines · {planet.factories} factories ·{" "}
                  {planet.defenses} defenses
                  {planet.has_stargate && " · stargate"}
                  {planet.has_mass_driver && " · mass driver"}
                </td>
              </tr>
              {(planet.defenses ?? 0) > 0 && (
                <tr>
                  <td>Defense coverage</td>
                  <td>
                    {Math.round((planet.defense_coverage ?? 0) * 100)}% of
                    bombs &amp; troops stopped
                  </td>
                </tr>
              )}
            </>
          )}
          {planet.starbase != null && (
            <tr>
              <td>Starbase</td>
              <td>
                {starbaseDesign?.name ?? "unknown design"}
                {(planet.starbase.damage ?? 0) > 0 &&
                  ` (${planet.starbase.damage} damage)`}
              </td>
            </tr>
          )}
        </tbody>
      </table>

      {fleetsInOrbit.length > 0 && (
        <>
          <h4>In orbit</h4>
          <div className="button-row wrap">
            {fleetsInOrbit.map((f) => (
              <button
                key={f.id}
                onClick={() =>
                  dispatch({ type: "select", selection: { kind: "fleet", id: f.id } })
                }
              >
                {f.name}
              </button>
            ))}
          </div>
        </>
      )}

      {mine && (
        <>
          <h4>Production queue</h4>
          {queue.length === 0 && <p className="muted">Queue is empty.</p>}
          <ul className="queue">
            {queue.map((item, i) => (
              <li key={i}>
                <span>
                  {item.quantity}× {item.item_type === "ship" || item.item_type === "starbase"
                    ? view?.ship_designs.find((d) => d.id === item.design_id)?.name ?? item.item_type
                    : item.item_type}
                  {(item.progress ?? 0) > 0 && (
                    <span className="muted"> (in progress)</span>
                  )}
                </span>
                <button onClick={() => removeItem(i)}>✕</button>
              </li>
            ))}
          </ul>
          <div className="button-row">
            <button onClick={() => addItem("mine")}>+ Mine</button>
            <button onClick={() => addItem("factory")}>+ Factory</button>
            <button onClick={() => addItem("defense")}>+ Defense</button>
            {!planet.has_stargate &&
              !queue.some((q) => q.item_type === "stargate") && (
                <button onClick={() => addItem("stargate")}>+ Stargate</button>
              )}
          </div>
          {!planet.has_mass_driver &&
            !queue.some((q) => q.item_type === "mass_driver") && (
              <div className="button-row">
                <button
                  title="Throws mineral packets at other planets — and catches theirs"
                  onClick={() => addItem("mass_driver")}
                >
                  + Mass driver
                </button>
              </div>
            )}
          {planet.has_mass_driver && <PacketLauncher planet={planet} />}
          {terraformAxes.length > 0 && (
            <div className="button-row wrap">
              {terraformAxes.map((axis) => (
                <button
                  key={axis}
                  title="Moves this axis 1 click toward your race's ideal"
                  onClick={() => addItem(`terraform_${axis}` as ProductionItem["item_type"])}
                >
                  + Terraform {axis}
                </button>
              ))}
            </div>
          )}
          {!hasDock && !queue.some((q) => q.item_type === "starbase") && (
            <p className="muted">
              Ships need a starbase dock — queue a starbase first.
            </p>
          )}
          <div className="button-row wrap">
            {buildableShips.map((d) => (
              <button
                key={d.id}
                disabled={!hasDock && !queue.some((q) => q.item_type === "starbase")}
                title={`${d.cost_resources} res · ${d.cost_ironium} Fe · ${d.cost_boranium} Bo · ${d.cost_germanium} Ge`}
                onClick={() => addItem("ship", d.id)}
              >
                + {d.name}
              </button>
            ))}
          </div>
          {buildableStarbases.length > 0 && (
            <div className="button-row wrap">
              {buildableStarbases.map((d) => (
                <button
                  key={d.id}
                  title={`Starbase · ${d.cost_resources} res (upgrades pay the delta)`}
                  onClick={() => addItem("starbase", d.id)}
                >
                  ⨁ {d.name}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
