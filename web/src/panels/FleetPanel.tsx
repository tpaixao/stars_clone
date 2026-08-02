// Fleet detail: composition, movement, colonize, cargo transfer.

import { useState } from "react";
import type {
  BattleTactic,
  FleetView,
  TargetPriority,
  WaypointTask,
} from "../api/client";
import { fleetRoute, useGameDispatch, useGameState } from "../state/gameStore";

const STARGATE_RANGE = 150; // mirrors rules.STARGATE_RANGE — keep in sync

export function FleetPanel({ fleet }: { fleet: FleetView }) {
  const state = useGameState();
  const { view, stagedOrders, targetingFleetId } = state;
  const dispatch = useGameDispatch();
  const [warp, setWarp] = useState(5);
  const [colonists, setColonists] = useState(25000);
  const [splitOpen, setSplitOpen] = useState(false);
  const [splitShipIds, setSplitShipIds] = useState<number[]>([]);
  const [transferTargetId, setTransferTargetId] = useState<number | null>(null);
  const [transferFuel, setTransferFuel] = useState(50);
  const mine = view != null && fleet.owner_id === view.player_id;

  if (!view) return null;

  const designs = new Map(view.ship_designs.map((d) => [d.id, d]));
  // The route under edit: this turn's staged one, else the route the fleet is
  // already flying. Either way it stays editable — amending a waypoint of an
  // underway fleet re-stages the whole route.
  const route = fleetRoute(state, fleet.id);
  const routeCancelled = route.staged && route.waypoints.length === 0;
  const stagedMines = stagedOrders.find(
    (o) => o.type === "lay_mines" && o.fleet_id === fleet.id,
  );
  const laying =
    stagedMines?.type === "lay_mines" ? stagedMines.active : fleet.laying_mines;
  const stagedJump = stagedOrders.find(
    (o) => o.type === "gate_jump" && o.fleet_id === fleet.id,
  );
  // Battle plan currently in effect for the editor: staged change wins,
  // else the plan the server reports on the fleet.
  const stagedPlan = stagedOrders.find(
    (o) => o.type === "battle_plan" && o.fleet_id === fleet.id,
  );
  const plan =
    stagedPlan?.type === "battle_plan"
      ? { tactic: stagedPlan.tactic, primary_target: stagedPlan.primary_target }
      : {
          tactic: fleet.battle_plan?.tactic ?? "attack",
          primary_target: fleet.battle_plan?.primary_target ?? "armed",
        };

  const cargo = fleet.ships.reduce(
    (acc, s) => ({
      ironium: acc.ironium + (s.cargo_ironium ?? 0),
      boranium: acc.boranium + (s.cargo_boranium ?? 0),
      germanium: acc.germanium + (s.cargo_germanium ?? 0),
      colonists: acc.colonists + (s.cargo_colonists ?? 0),
    }),
    { ironium: 0, boranium: 0, germanium: 0, colonists: 0 },
  );
  const fuel = fleet.ships.reduce((sum, s) => sum + s.fuel, 0);
  const hasColonizer = fleet.ships.some(
    (s) => designs.get(s.design_id)?.is_colonizer,
  );
  const hasMineLayer = fleet.ships.some(
    (s) => (designs.get(s.design_id)?.mine_laying ?? 0) > 0,
  );
  const mineKind = fleet.ships
    .map((s) => designs.get(s.design_id))
    .find((d) => (d?.mine_laying ?? 0) > 0)?.mine_type;
  const hasMiningRobots = fleet.ships.some(
    (s) => (designs.get(s.design_id)?.mining_rate ?? 0) > 0,
  );
  const miningRate = fleet.ships.reduce(
    (sum, s) => sum + (designs.get(s.design_id)?.mining_rate ?? 0),
    0,
  );
  const stagedMining = stagedOrders.find(
    (o) => o.type === "remote_mine" && o.fleet_id === fleet.id,
  );
  const mining =
    stagedMining?.type === "remote_mine"
      ? stagedMining.active
      : fleet.remote_mining;
  const stagedScrap = stagedOrders.find(
    (o) => o.type === "scrap" && o.fleet_id === fleet.id,
  );

  // Co-located planets
  const at = (px: number, py: number) =>
    Math.hypot(px - fleet.x, py - fleet.y) <= 0.1;
  // Other own fleets at this position, mergeable into this one.
  const coLocatedOwnFleets = view.my_fleets.filter(
    (f) => f.id !== fleet.id && at(f.x, f.y),
  );
  const stagedMerge = stagedOrders.find(
    (o) => o.type === "merge" && o.target_fleet_id === fleet.id,
  );
  const stagedSplit = stagedOrders.find(
    (o) => o.type === "split" && o.fleet_id === fleet.id,
  );
  const atOwnPlanet = view.my_planets.find((p) => at(p.x, p.y));
  const atUnownedPlanet = [...view.scanned_planets, ...(view.known_planets ?? [])].find(
    (p) => p.owner_id == null && at(p.x, p.y),
  );
  const atEnemyPlanet = view.scanned_planets.find(
    (p) => p.owner_id != null && p.owner_id !== view.player_id && at(p.x, p.y),
  );

  // Planet (if any) sitting at a given waypoint, for on-arrival task controls.
  const allKnownPlanets = [
    ...view.my_planets,
    ...view.scanned_planets,
    ...(view.known_planets ?? []),
  ];
  const planetAtWaypoint = (px: number, py: number) =>
    allKnownPlanets.find((p) => Math.hypot(p.x - px, p.y - py) <= 0.1);

  // Stargate jump: from an owned gated planet to another within range.
  const sourceGate = atOwnPlanet && atOwnPlanet.has_stargate ? atOwnPlanet : null;
  const gateTargets = sourceGate
    ? view.my_planets.filter(
        (p) =>
          p.has_stargate &&
          p.id !== sourceGate.id &&
          Math.hypot(p.x - sourceGate.x, p.y - sourceGate.y) <= STARGATE_RANGE,
      )
    : [];

  // Cumulative ETA (turns) for each waypoint of the route at warp² LY/turn.
  const etas: number[] = [];
  {
    let px = fleet.x;
    let py = fleet.y;
    let t = 0;
    for (const wp of route.waypoints) {
      t += Math.hypot(wp.x - px, wp.y - py) / (wp.warp_speed * wp.warp_speed);
      etas.push(Math.max(1, Math.ceil(t)));
      px = wp.x;
      py = wp.y;
    }
  }

  // Per-design row label: name + hull; enemy designs render "stats unknown"
  // until met in battle (the battle-scan rule redacts them to zeros)
  const hullNames = new Map((view.hulls ?? []).map((h) => [h.id, h.name]));
  const shipSummary = new Map<string, number>();
  for (const s of fleet.ships) {
    const design = designs.get(s.design_id);
    let label = design?.name ?? `design ${s.design_id}`;
    if (design?.hull_id != null) {
      label += ` (${hullNames.get(design.hull_id) ?? "?"})`;
    }
    if (!mine && design != null && (design.fuel_capacity ?? 0) === 0) {
      label += " — stats unknown";
    }
    shipSummary.set(label, (shipSummary.get(label) ?? 0) + 1);
  }

  return (
    <div className="panel">
      <h3>
        {fleet.name}
        {!mine && <span className="tag enemy">enemy</span>}
      </h3>
      <table className="stats">
        <tbody>
          <tr>
            <td>Ships</td>
            <td>
              {[...shipSummary.entries()]
                .map(([name, n]) => `${n}× ${name}`)
                .join(", ")}
            </td>
          </tr>
          <tr><td>Position</td><td>({fleet.x.toFixed(1)}, {fleet.y.toFixed(1)})</td></tr>
          {mine && <tr><td>Fuel</td><td>{fuel}</td></tr>}
          {mine && (
            <tr>
              <td>Cargo</td>
              <td>
                Fe {cargo.ironium} · Bo {cargo.boranium} · Ge {cargo.germanium} ·{" "}
                {cargo.colonists.toLocaleString()} colonists
              </td>
            </tr>
          )}
          {/* Own routes are editable below; an enemy's is redacted anyway. */}
          {!mine && fleet.waypoints.length > 0 && (
            <tr>
              <td>Heading</td>
              <td>
                ({fleet.waypoints[0].x.toFixed(0)},{" "}
                {fleet.waypoints[0].y.toFixed(0)}) · warp{" "}
                {fleet.waypoints[0].warp_speed}
              </td>
            </tr>
          )}
        </tbody>
      </table>

      {mine && (
        <>
          <h4>Movement</h4>
          <div className="button-row">
            <label>
              Warp{" "}
              <select
                value={warp}
                onChange={(e) => {
                  const w = Number(e.target.value);
                  setWarp(w);
                  // While adding waypoints, retune the warp for the next legs
                  if (targetingFleetId === fleet.id)
                    dispatch({ type: "start_targeting", fleetId: fleet.id, warp: w });
                }}
              >
                {[...Array(10)].map((_, i) => (
                  <option key={i + 1} value={i + 1}>{i + 1}</option>
                ))}
              </select>
            </label>
            {targetingFleetId === fleet.id ? (
              <button onClick={() => dispatch({ type: "cancel_targeting" })}>
                Done adding
              </button>
            ) : (
              <button
                onClick={() =>
                  dispatch({ type: "start_targeting", fleetId: fleet.id, warp })
                }
              >
                {route.waypoints.length > 0 ? "Add waypoints…" : "Set route…"}
              </button>
            )}
            {route.staged && !routeCancelled && (
              <span className="muted">staged</span>
            )}
          </div>

          {routeCancelled && (
            <div className="waypoint-list">
              <p className="muted">
                Route cancelled — the fleet holds position at the end of this
                turn.
              </p>
              <button
                onClick={() => dispatch({ type: "revert_route", fleetId: fleet.id })}
              >
                Keep flying the current route
              </button>
            </div>
          )}

          {route.waypoints.length > 0 && (
            <div className="waypoint-list">
              <ol>
                {route.waypoints.map((wp, i) => {
                  const wpPlanet = planetAtWaypoint(wp.x, wp.y);
                  const canColonize =
                    wpPlanet != null &&
                    wpPlanet.owner_id == null &&
                    hasColonizer &&
                    (wpPlanet.hab ?? 0) >= 1;
                  const canTransfer =
                    wpPlanet != null && wpPlanet.owner_id === view.player_id;
                  const canInvade =
                    wpPlanet != null &&
                    wpPlanet.owner_id != null &&
                    wpPlanet.owner_id !== view.player_id &&
                    cargo.colonists > 0;
                  const canMine =
                    wpPlanet != null &&
                    wpPlanet.owner_id == null &&
                    hasMiningRobots;
                  const taskValue =
                    wp.task?.kind === "colonize"
                      ? "colonize"
                      : wp.task?.kind === "invade"
                        ? "invade"
                        : wp.task?.kind === "remote_mine"
                          ? "remote_mine"
                          : wp.task?.kind === "transfer"
                            ? wp.task.colonists > 0
                              ? "load"
                              : "unload"
                            : "";
                  const onTask = (value: string) => {
                    const planetId = wpPlanet?.id ?? 0;
                    let task: WaypointTask | null = null;
                    if (value === "colonize") {
                      task = {
                        kind: "colonize",
                        planet_id: planetId,
                        ironium: 0,
                        boranium: 0,
                        germanium: 0,
                        colonists: 0,
                      };
                    } else if (value === "load") {
                      task = {
                        kind: "transfer",
                        planet_id: planetId,
                        ironium: 0,
                        boranium: 0,
                        germanium: 0,
                        colonists,
                      };
                    } else if (value === "unload") {
                      task = {
                        kind: "transfer",
                        planet_id: planetId,
                        ironium: -cargo.ironium,
                        boranium: -cargo.boranium,
                        germanium: -cargo.germanium,
                        colonists: -cargo.colonists,
                      };
                    } else if (value === "invade") {
                      task = {
                        kind: "invade",
                        planet_id: planetId,
                        ironium: 0,
                        boranium: 0,
                        germanium: 0,
                        colonists: cargo.colonists,
                      };
                    } else if (value === "remote_mine") {
                      task = {
                        kind: "remote_mine",
                        planet_id: planetId,
                        ironium: 0,
                        boranium: 0,
                        germanium: 0,
                        colonists: 0,
                      };
                    }
                    dispatch({
                      type: "stage_waypoint_task",
                      fleetId: fleet.id,
                      index: i,
                      task,
                    });
                  };
                  return (
                    <li key={i}>
                      <span>
                        ({wp.x.toFixed(0)}, {wp.y.toFixed(0)})
                        {` · ~${etas[i]}t`}
                        {wpPlanet != null && ` · ${wpPlanet.name}`}
                      </span>
                      <select
                        className="warp-select"
                        value={wp.warp_speed}
                        title="Warp speed on this leg"
                        onChange={(e) =>
                          dispatch({
                            type: "set_waypoint_warp",
                            fleetId: fleet.id,
                            index: i,
                            warp: Number(e.target.value),
                          })
                        }
                      >
                        {[...Array(10)].map((_, w) => (
                          <option key={w + 1} value={w + 1}>
                            warp {w + 1}
                          </option>
                        ))}
                      </select>
                      <button
                        title="Remove this waypoint"
                        onClick={() =>
                          dispatch({ type: "remove_waypoint", fleetId: fleet.id, index: i })
                        }
                      >
                        ✕
                      </button>
                      {(canColonize || canTransfer || canInvade || canMine) && (
                        <select
                          className="task-select"
                          value={taskValue}
                          onChange={(e) => onTask(e.target.value)}
                          title="Task on arrival"
                        >
                          <option value="">Move only</option>
                          {canColonize && (
                            <option value="colonize">Colonize on arrival</option>
                          )}
                          {canTransfer && (
                            <option value="load">Load colonists on arrival</option>
                          )}
                          {canTransfer && (
                            <option value="unload">Unload cargo on arrival</option>
                          )}
                          {canInvade && (
                            <option value="invade">Invade on arrival</option>
                          )}
                          {canMine && (
                            <option value="remote_mine">
                              Start mining on arrival
                            </option>
                          )}
                        </select>
                      )}
                    </li>
                  );
                })}
              </ol>
              <div className="button-row wrap">
                <button
                  onClick={() =>
                    dispatch({ type: "clear_waypoints", fleetId: fleet.id })
                  }
                >
                  {route.staged ? "Clear route" : "Cancel route"}
                </button>
                {route.staged && fleet.waypoints.length > 0 && (
                  <button
                    title="Discard this turn's edits and fly the route as ordered"
                    onClick={() =>
                      dispatch({ type: "revert_route", fleetId: fleet.id })
                    }
                  >
                    Revert changes
                  </button>
                )}
              </div>
            </div>
          )}

          <h4>Battle plan</h4>
          <div className="button-row">
            <label>
              Tactic{" "}
              <select
                value={plan.tactic}
                onChange={(e) =>
                  dispatch({
                    type: "stage_battle_plan",
                    fleetId: fleet.id,
                    tactic: e.target.value as BattleTactic,
                    primaryTarget: plan.primary_target as TargetPriority,
                  })
                }
              >
                <option value="attack">Attack</option>
                <option value="disengage">Disengage</option>
              </select>
            </label>
            <label>
              Target{" "}
              <select
                value={plan.primary_target}
                onChange={(e) =>
                  dispatch({
                    type: "stage_battle_plan",
                    fleetId: fleet.id,
                    tactic: plan.tactic as BattleTactic,
                    primaryTarget: e.target.value as TargetPriority,
                  })
                }
              >
                <option value="armed">Armed ships</option>
                <option value="unarmed">Unarmed ships</option>
                <option value="starbase">Starbases</option>
                <option value="any">Anything</option>
              </select>
            </label>
            {stagedPlan && <span className="muted">staged</span>}
          </div>
          <p className="muted">
            {plan.tactic === "disengage"
              ? "Withholds fire and flees the battle after the opening rounds."
              : "Closes range and fires; priority targets are shot first."}
          </p>

          {(fleet.ships.length > 1 || coLocatedOwnFleets.length > 0) && (
            <>
              <h4>Organize</h4>
              <div className="button-row wrap">
                {fleet.ships.length > 1 && (
                  <button onClick={() => setSplitOpen(!splitOpen)}>
                    {splitOpen ? "Cancel split" : "Split fleet…"}
                  </button>
                )}
                {coLocatedOwnFleets.length > 0 && (
                  <button
                    disabled={stagedMerge != null}
                    title="Merge every co-located fleet of yours into this one"
                    onClick={() =>
                      dispatch({
                        type: "stage_merge",
                        fleetIds: [fleet.id, ...coLocatedOwnFleets.map((f) => f.id)],
                        targetFleetId: fleet.id,
                      })
                    }
                  >
                    {stagedMerge
                      ? "✓ Merge staged"
                      : `Merge ${coLocatedOwnFleets.length} fleet${
                          coLocatedOwnFleets.length === 1 ? "" : "s"
                        } here`}
                  </button>
                )}
              </div>
              {coLocatedOwnFleets.length > 0 && (
                <div className="button-row wrap">
                  <select
                    value={transferTargetId ?? coLocatedOwnFleets[0].id}
                    onChange={(e) => setTransferTargetId(Number(e.target.value))}
                    title="Transfer target fleet"
                  >
                    {coLocatedOwnFleets.map((f) => (
                      <option key={f.id} value={f.id}>{f.name}</option>
                    ))}
                  </select>
                  <input
                    type="number"
                    min={0}
                    step={10}
                    value={transferFuel}
                    onChange={(e) => setTransferFuel(Number(e.target.value))}
                    title="Fuel to send"
                  />
                  <button
                    disabled={transferFuel <= 0 || transferFuel > fuel}
                    onClick={() =>
                      dispatch({
                        type: "stage_fleet_transfer",
                        fleetId: fleet.id,
                        targetFleetId: transferTargetId ?? coLocatedOwnFleets[0].id,
                        ironium: 0,
                        boranium: 0,
                        germanium: 0,
                        colonists: 0,
                        fuel: transferFuel,
                      })
                    }
                  >
                    Give fuel
                  </button>
                  <button
                    disabled={
                      cargo.ironium + cargo.boranium + cargo.germanium + cargo.colonists === 0
                    }
                    onClick={() =>
                      dispatch({
                        type: "stage_fleet_transfer",
                        fleetId: fleet.id,
                        targetFleetId: transferTargetId ?? coLocatedOwnFleets[0].id,
                        ironium: cargo.ironium,
                        boranium: cargo.boranium,
                        germanium: cargo.germanium,
                        colonists: cargo.colonists,
                        fuel: 0,
                      })
                    }
                  >
                    Give all cargo
                  </button>
                </div>
              )}
              {splitOpen && (
                <div className="waypoint-list">
                  <ul>
                    {fleet.ships.map((s) => {
                      const design = designs.get(s.design_id);
                      const checked = splitShipIds.includes(s.id);
                      return (
                        <li key={s.id}>
                          <label>
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setSplitShipIds(
                                  checked
                                    ? splitShipIds.filter((id) => id !== s.id)
                                    : [...splitShipIds, s.id],
                                )
                              }
                            />{" "}
                            {design?.name ?? `design ${s.design_id}`} #{s.id}
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                  <button
                    disabled={
                      splitShipIds.length === 0 ||
                      splitShipIds.length >= fleet.ships.length
                    }
                    onClick={() => {
                      dispatch({
                        type: "stage_split",
                        fleetId: fleet.id,
                        shipIds: splitShipIds,
                        newFleetName: `${fleet.name} det.`,
                      });
                      setSplitOpen(false);
                      setSplitShipIds([]);
                    }}
                  >
                    Split {splitShipIds.length} ship
                    {splitShipIds.length === 1 ? "" : "s"} into a new fleet
                  </button>
                  {splitShipIds.length >= fleet.ships.length && (
                    <p className="muted">Leave at least one ship behind.</p>
                  )}
                  {stagedSplit && <p className="muted">A split is already staged.</p>}
                </div>
              )}
            </>
          )}

          {hasMineLayer && (
            <>
              <h4>Mines</h4>
              <button
                onClick={() =>
                  dispatch({
                    type: "stage_lay_mines",
                    fleetId: fleet.id,
                    active: !laying,
                  })
                }
              >
                {laying ? "Stop laying mines" : "Lay mines"}
              </button>
              <p className="muted">
                {laying
                  ? `Deposits ${(mineKind ?? "standard").replace("_", " ")} mines each turn while stationary.`
                  : `Hold position to build a ${(mineKind ?? "standard").replace("_", " ")} minefield.`}
              </p>
            </>
          )}

          {hasMiningRobots && (
            <>
              <h4>Remote mining</h4>
              <button
                onClick={() =>
                  dispatch({
                    type: "stage_remote_mine",
                    fleetId: fleet.id,
                    active: !mining,
                  })
                }
              >
                {mining ? "Stop mining" : `Mine here (${miningRate} kT/turn)`}
              </button>
              <p className="muted">
                Robots dig uninhabited worlds only; the ore piles up on the
                surface for a freighter to collect.
              </p>
            </>
          )}

          {atOwnPlanet && (
            <>
              <h4>Scrap</h4>
              <button
                disabled={stagedScrap != null}
                onClick={() =>
                  dispatch({
                    type: "stage_scrap",
                    fleetId: fleet.id,
                    planetId: atOwnPlanet.id,
                  })
                }
              >
                {stagedScrap
                  ? "✓ Scrapping staged"
                  : `Scrap at ${atOwnPlanet.name}`}
              </button>
              <p className="muted">
                {atOwnPlanet.starbase != null
                  ? "The starbase dismantles hulls properly — a better mineral return."
                  : "Without a starbase, much of the hull is lost."}
              </p>
            </>
          )}

          {sourceGate && gateTargets.length > 0 && (
            <>
              <h4>Stargate</h4>
              <div className="button-row wrap">
                {gateTargets.map((p) => {
                  const selected =
                    stagedJump?.type === "gate_jump" &&
                    stagedJump.target_planet_id === p.id;
                  return (
                    <button
                      key={p.id}
                      disabled={selected}
                      onClick={() =>
                        dispatch({
                          type: "stage_gate_jump",
                          fleetId: fleet.id,
                          targetPlanetId: p.id,
                        })
                      }
                    >
                      {selected ? "✓ " : "Jump to "}
                      {p.name}
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {hasColonizer && atUnownedPlanet && (
            <>
              <h4>Colonize</h4>
              <button
                disabled={cargo.colonists <= 0 || (atUnownedPlanet.hab ?? 0) < 1}
                onClick={() =>
                  dispatch({
                    type: "stage_colonize",
                    fleetId: fleet.id,
                    planetId: atUnownedPlanet.id,
                  })
                }
              >
                Colonize {atUnownedPlanet.name} ({atUnownedPlanet.hab}% hab)
              </button>
              {cargo.colonists <= 0 && (
                <p className="muted">Load colonists at an owned planet first.</p>
              )}
            </>
          )}

          {atEnemyPlanet && cargo.colonists > 0 && (
            <>
              <h4>Invade {atEnemyPlanet.name}</h4>
              {atEnemyPlanet.starbase != null ? (
                <p className="muted">
                  A starbase protects {atEnemyPlanet.name} — destroy it first.
                </p>
              ) : (
                <button
                  onClick={() =>
                    dispatch({
                      type: "stage_invade",
                      fleetId: fleet.id,
                      planetId: atEnemyPlanet.id,
                      colonists: cargo.colonists,
                    })
                  }
                >
                  Drop {cargo.colonists.toLocaleString()} troops
                </button>
              )}
              <p className="muted">
                Defenses thin the landing force; defenders fight at better
                than 1:1 odds.
              </p>
            </>
          )}

          {atOwnPlanet && (
            <>
              <h4>Transfer at {atOwnPlanet.name}</h4>
              <div className="button-row">
                <input
                  type="number"
                  min={0}
                  step={1000}
                  value={colonists}
                  onChange={(e) => setColonists(Number(e.target.value))}
                />
                <button
                  onClick={() =>
                    dispatch({
                      type: "stage_transfer",
                      fleetId: fleet.id,
                      planetId: atOwnPlanet.id,
                      ironium: 0,
                      boranium: 0,
                      germanium: 0,
                      colonists,
                    })
                  }
                >
                  Load colonists
                </button>
                <button
                  onClick={() =>
                    dispatch({
                      type: "stage_transfer",
                      fleetId: fleet.id,
                      planetId: atOwnPlanet.id,
                      ironium: -cargo.ironium,
                      boranium: -cargo.boranium,
                      germanium: -cargo.germanium,
                      colonists: -cargo.colonists,
                    })
                  }
                >
                  Unload all
                </button>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
