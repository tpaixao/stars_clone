// Ship Designer: full-screen overlay opened from the TurnBar.
// Left rail = design list (in-service counts, PENDING badges, delete);
// main area = hull picker + slot grid + engine-backed stat preview.
// On a phone there is no room for both, so the two become tabs.
//
// Stat/cost/validation preview comes from POST /preview-design (debounced
// ~300 ms) — the client never re-implements compile math. Creating stages a
// create_design order into the normal orders document, so new designs come
// into existence when the turn processes (shown as PENDING until then).

import { useEffect, useMemo, useState } from "react";
import {
  api,
  type ComponentView,
  type DesignView,
  type HullView,
  type PreviewDesignResponse,
  type Session,
} from "../api/client";
import { useIsMobile } from "../mobile/useIsMobile";
import { useGameDispatch, useGameState } from "../state/gameStore";

const DESIGN_CAP = 16;
const PREVIEW_DEBOUNCE_MS = 300;

function techLabel(reqs: Record<string, number>): string {
  const parts = Object.entries(reqs).map(([f, lvl]) => `${f.slice(0, 6)} ${lvl}`);
  return parts.length > 0 ? parts.join(", ") : "—";
}

function componentSummary(c: ComponentView): string {
  if (c.slot === "engine")
    return `eff ${c.warp_efficiency}${c.fuel_bonus ? ` · +${c.fuel_bonus} fuel` : ""}`;
  if (c.kind === "beam") return `beam ${c.attack}`;
  if (c.kind === "torpedo") return `torp ${c.attack} (acc ${c.accuracy})`;
  if (c.armor > 0) return `armor +${c.armor}`;
  if (c.shield > 0) return `shield +${c.shield}`;
  if (c.scanner_range > 0) return `scanner ${c.scanner_range}`;
  if (c.computer_bonus > 0) return `+${c.computer_bonus} torp accuracy`;
  if (c.jammer_penalty > 0) return `−${c.jammer_penalty} enemy accuracy`;
  if (c.is_colonizer) return `colonize · +${c.cargo} kT`;
  if (c.cargo > 0) return `+${c.cargo} kT cargo`;
  if (c.fuel_bonus > 0) return `+${c.fuel_bonus} fuel`;
  return "";
}

function fitsSlot(c: ComponentView, slotType: string): boolean {
  if (slotType === "general") return c.slot !== "engine";
  return c.slot === slotType;
}

export function ShipDesigner({
  session,
  onClose,
}: {
  session: Session;
  onClose: () => void;
}) {
  const { view, stagedOrders } = useGameState();
  const dispatch = useGameDispatch();

  const hulls = useMemo(() => view?.hulls ?? [], [view]);
  const components = useMemo(() => view?.components ?? [], [view]);
  const firstAvailable = hulls.find((h) => h.available);

  const [name, setName] = useState("");
  const [hullId, setHullId] = useState<number | null>(firstAvailable?.id ?? null);
  const [slotFills, setSlotFills] = useState<(number | null)[]>(
    firstAvailable ? firstAvailable.slots.map(() => null) : [],
  );
  const [carryNote, setCarryNote] = useState<string | null>(null);
  const [preview, setPreview] = useState<PreviewDesignResponse | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const isMobile = useIsMobile();
  const [mobileTab, setMobileTab] = useState<"list" | "form">("form");

  const hull = hulls.find((h) => h.id === hullId) ?? null;

  // Debounced engine-backed preview
  useEffect(() => {
    if (!hull) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    const id = setTimeout(async () => {
      try {
        const result = await api.previewDesign(session, {
          name,
          hull_id: hull.id,
          slot_fills: slotFills,
        });
        if (!cancelled) {
          setPreview(result);
          setPreviewError(null);
        }
      } catch (e) {
        if (!cancelled)
          setPreviewError(e instanceof Error ? e.message : String(e));
      }
    }, PREVIEW_DEBOUNCE_MS);
    return () => {
      cancelled = true;
      clearTimeout(id);
    };
  }, [session, hull, name, slotFills]);

  if (!view) return null;

  // --- design list data ---
  const myDesigns = view.ship_designs.filter(
    (d) => d.owner_id == null || d.owner_id === view.player_id,
  );
  const pendingCreates = stagedOrders.filter((o) => o.type === "create_design");
  const stagedDeletes = new Set(
    stagedOrders.flatMap((o) => (o.type === "delete_design" ? [o.design_id] : [])),
  );
  const ownCount = myDesigns.filter((d) => d.owner_id === view.player_id).length;
  const totalCount = ownCount + pendingCreates.length;

  const shipsInService = new Map<number, number>();
  for (const f of view.my_fleets)
    for (const s of f.ships)
      shipsInService.set(s.design_id, (shipsInService.get(s.design_id) ?? 0) + 1);
  const queuedDesigns = new Set(
    view.my_planets.flatMap((p) =>
      (p.production_queue ?? []).flatMap((i) =>
        i.item_type === "ship" && i.design_id != null ? [i.design_id] : [],
      ),
    ),
  );

  const hullName = (id: number | null | undefined) =>
    hulls.find((h) => h.id === id)?.name ?? "legacy";

  const switchHull = (next: HullView) => {
    // Carry over fills that are still slot-compatible, drop the rest
    const byId = new Map(components.map((c) => [c.id, c]));
    let dropped = 0;
    const remaining = slotFills.filter((f): f is number => f != null);
    const nextFills = next.slots.map((slotType) => {
      const idx = remaining.findIndex((f) => {
        const comp = byId.get(f);
        return comp != null && fitsSlot(comp, slotType);
      });
      if (idx === -1) return null;
      const [kept] = remaining.splice(idx, 1);
      return kept;
    });
    dropped = remaining.length;
    setHullId(next.id);
    setSlotFills(nextFills);
    setCarryNote(
      dropped > 0 ? `${dropped} component${dropped === 1 ? "" : "s"} dropped (no fitting slot)` : null,
    );
  };

  const setSlot = (index: number, value: number | null) => {
    setSlotFills((fills) => fills.map((f, i) => (i === index ? value : f)));
    setCarryNote(null);
  };

  const stats = preview?.stats ?? null;
  const canCreate =
    hull != null &&
    preview != null &&
    preview.valid &&
    name.trim().length > 0 &&
    totalCount < DESIGN_CAP;

  const create = () => {
    if (!hull || !canCreate) return;
    dispatch({
      type: "stage_create_design",
      name: name.trim(),
      hullId: hull.id,
      slotFills,
    });
    setName("");
  };

  const deletable = (d: DesignView) =>
    d.owner_id === view.player_id &&
    (shipsInService.get(d.id) ?? 0) === 0 &&
    !queuedDesigns.has(d.id);

  return (
    <div className="designer-overlay">
      <div className="designer">
        <header className="designer-header">
          <h2>Ship Designer</h2>
          <span className={`muted${totalCount >= DESIGN_CAP - 2 ? " warn" : ""}`}>
            {totalCount}/{DESIGN_CAP} designs
          </span>
          <span className="spacer" />
          <button onClick={onClose}>✕ Close</button>
        </header>

        {isMobile && (
          <div className="designer-tabs">
            <button
              className={mobileTab === "list" ? "active" : ""}
              onClick={() => setMobileTab("list")}
            >
              My designs
            </button>
            <button
              className={mobileTab === "form" ? "active" : ""}
              onClick={() => setMobileTab("form")}
            >
              New design
            </button>
          </div>
        )}

        <div className="designer-body">
          {(!isMobile || mobileTab === "list") && (
          <aside className="design-list">
            <h4>My designs</h4>
            <ul>
              {myDesigns.map((d) => (
                <li key={d.id} className={stagedDeletes.has(d.id) ? "deleting" : ""}>
                  <div>
                    <strong>{d.name}</strong>
                    {d.owner_id == null && <span className="tag">shared</span>}
                    {stagedDeletes.has(d.id) && (
                      <span className="tag enemy">deleting</span>
                    )}
                    <div className="muted">
                      {hullName(d.hull_id)} · {shipsInService.get(d.id) ?? 0} in
                      service
                    </div>
                    <div className="muted">
                      {(d.beam_attack ?? 0) + (d.torpedo_attack ?? 0) > 0
                        ? `beam ${d.beam_attack} · torp ${d.torpedo_attack} · `
                        : ""}
                      armor {d.armor}
                      {(d.shields ?? 0) > 0 ? ` +${d.shields}🛡` : ""}
                      {(d.cargo_capacity ?? 0) > 0 ? ` · ${d.cargo_capacity} kT` : ""}
                    </div>
                  </div>
                  {deletable(d) && !stagedDeletes.has(d.id) && (
                    <button
                      title="Stage deletion (processes with the turn)"
                      onClick={() =>
                        dispatch({ type: "stage_delete_design", designId: d.id })
                      }
                    >
                      ✕
                    </button>
                  )}
                </li>
              ))}
              {pendingCreates.map(
                (o, i) =>
                  o.type === "create_design" && (
                    <li key={`pending-${i}`}>
                      <div>
                        <strong>{o.name}</strong>
                        <span className="tag pending">PENDING ⏳</span>
                        <div className="muted">
                          {hullName(o.hull_id)} · buildable next turn
                        </div>
                      </div>
                      <button
                        title="Unstage this design"
                        onClick={() =>
                          dispatch({
                            type: "unstage",
                            index: stagedOrders.indexOf(o),
                          })
                        }
                      >
                        ✕
                      </button>
                    </li>
                  ),
              )}
            </ul>
          </aside>
          )}

          {(!isMobile || mobileTab === "form") && (
          <section className="design-form">
            <div className="button-row">
              <label>
                Name{" "}
                <input
                  value={name}
                  placeholder="Sabre MkII"
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label>
                Hull{" "}
                <select
                  value={hullId ?? ""}
                  onChange={(e) => {
                    const next = hulls.find((h) => h.id === Number(e.target.value));
                    if (next) switchHull(next);
                  }}
                >
                  {hulls.map((h) => (
                    <option key={h.id} value={h.id} disabled={!h.available}>
                      {h.name}
                      {!h.available ? ` — needs ${techLabel(h.tech_requirements)}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              {hull && (
                <span className="muted">
                  requires {techLabel(hull.tech_requirements)}{" "}
                  {hull.available ? "✓" : "✗"}
                </span>
              )}
            </div>
            {carryNote && <p className="muted">{carryNote}</p>}

            {hull && (
              <div className="slot-grid">
                {hull.slots.map((slotType, i) => {
                  const fitting = components.filter((c) => fitsSlot(c, slotType));
                  return (
                    <label key={i} className="slot-card">
                      <span className="slot-type">{slotType.toUpperCase()}</span>
                      <select
                        value={slotFills[i] ?? ""}
                        onChange={(e) =>
                          setSlot(i, e.target.value === "" ? null : Number(e.target.value))
                        }
                      >
                        <option value="">(empty)</option>
                        {fitting.map((c) => (
                          <option key={c.id} value={c.id} disabled={!c.available}>
                            {c.name} — {componentSummary(c)}
                            {!c.available
                              ? ` (needs ${techLabel(c.tech_requirements)})`
                              : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                  );
                })}
              </div>
            )}

            {stats && (
              <div className="design-preview">
                <span>
                  beam {stats.beam_attack} · torp {stats.torpedo_attack}
                  {(stats.torpedo_attack ?? 0) > 0
                    ? ` (acc ${stats.torpedo_accuracy})`
                    : " (acc —)"}{" "}
                  · shields {stats.shields}
                </span>
                <span>
                  armor {stats.armor} · cargo {stats.cargo_capacity} kT · fuel{" "}
                  {stats.fuel_capacity}
                </span>
                <span>
                  scanner {stats.scanner_range} · warp eff {stats.warp_efficiency}
                  {(stats.penetrating_range ?? 0) > 0
                    ? ` · penetrating ${stats.penetrating_range}`
                    : ""}
                  {stats.is_colonizer ? " · colonizer" : ""}
                </span>
                {((stats.cloak ?? 0) > 0 ||
                  (stats.tachyon ?? 0) > 0 ||
                  (stats.mining_rate ?? 0) > 0 ||
                  (stats.mine_laying ?? 0) > 0 ||
                  (stats.bomb_kill_pct ?? 0) + (stats.bomb_smart_pct ?? 0) > 0) && (
                  <span>
                    {(stats.cloak ?? 0) > 0
                      ? `cloak ${Math.round((stats.cloak ?? 0) * 100)}% · `
                      : ""}
                    {(stats.tachyon ?? 0) > 0
                      ? `tachyon ${Math.round((stats.tachyon ?? 0) * 100)}% · `
                      : ""}
                    {(stats.mining_rate ?? 0) > 0
                      ? `mining ${stats.mining_rate} kT/turn · `
                      : ""}
                    {(stats.mine_laying ?? 0) > 0
                      ? `lays ${stats.mine_laying} ${(stats.mine_type ?? "standard").replace("_", " ")} mines/turn · `
                      : ""}
                    {(stats.bomb_kill_pct ?? 0) + (stats.bomb_smart_pct ?? 0) > 0
                      ? `bombs ${(((stats.bomb_kill_pct ?? 0) + (stats.bomb_smart_pct ?? 0)) * 100).toFixed(1)}%/turn`
                      : ""}
                  </span>
                )}
                <span>
                  cost {stats.cost_resources} res · {stats.cost_ironium} Fe ·{" "}
                  {stats.cost_boranium} Bo · {stats.cost_germanium} Ge
                </span>
              </div>
            )}
            {previewError && <p className="error">{previewError}</p>}

            <div className="button-row">
              <button className="primary" disabled={!canCreate} onClick={create}>
                Create design
              </button>
              {preview != null && preview.errors.length > 0 && (
                <span className="error">⚠ {preview.errors.join(" · ")}</span>
              )}
              {totalCount >= DESIGN_CAP && (
                <span className="error">⚠ design cap reached</span>
              )}
            </div>
            <p className="muted">
              New designs are part of your turn: they become buildable after you
              submit and the turn processes.
            </p>
          </section>
          )}
        </div>
      </div>
    </div>
  );
}
