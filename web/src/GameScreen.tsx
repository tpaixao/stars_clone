// In-game screen: map + side panels, polling for turn completion.

import { useEffect, useRef, useState } from "react";
import { api, type Session } from "./api/client";
import { BattleVCR } from "./battle/BattleVCR";
import { ShipDesigner } from "./designer/ShipDesigner";
import { StarMapCanvas } from "./map/StarMapCanvas";
import { MobileGameShell } from "./mobile/MobileGameShell";
import { useIsMobile } from "./mobile/useIsMobile";
import { FleetPanel } from "./panels/FleetPanel";
import { MessagesPanel } from "./panels/MessagesPanel";
import { PlanetPanel } from "./panels/PlanetPanel";
import { RelationsPanel } from "./panels/RelationsPanel";
import { ResearchPanel } from "./panels/ResearchPanel";
import { ScorePanel } from "./panels/ScorePanel";
import { TurnBar } from "./panels/TurnBar";
import { useGameDispatch, useGameState } from "./state/gameStore";

const POLL_MS = 3000;

export function GameScreen({
  session,
  onLeave,
}: {
  session: Session;
  onLeave: () => void;
}) {
  const state = useGameState();
  const dispatch = useGameDispatch();
  const { view, selection } = state;
  const isMobile = useIsMobile();
  const [designerOpen, setDesignerOpen] = useState(false);
  const viewTurnRef = useRef<number | null>(null);
  viewTurnRef.current = view?.turn ?? null;

  // Initial load + polling
  useEffect(() => {
    let cancelled = false;

    const loadView = async (isNewTurn: boolean) => {
      const v = await api.view(session);
      if (cancelled) return;
      dispatch(isNewTurn ? { type: "new_turn", view: v } : { type: "view_loaded", view: v });
    };

    const poll = async () => {
      try {
        const meta = await api.gameMeta(session.gameId);
        if (cancelled) return;
        dispatch({ type: "meta_loaded", meta });
        const current = viewTurnRef.current;
        if (current !== null && meta.current_turn > current) {
          await loadView(true);
        }
      } catch {
        /* transient network errors: keep polling */
      }
    };

    loadView(false).catch((e) =>
      dispatch({ type: "error", message: e instanceof Error ? e.message : String(e) }),
    );
    poll();
    const id = setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [session, dispatch]);

  // Esc cancels destination targeting
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") dispatch({ type: "cancel_targeting" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dispatch]);

  if (!view) {
    return <div className="loading">Loading game…</div>;
  }

  const selectedPlanet =
    selection?.kind === "planet"
      ? [...view.my_planets, ...view.scanned_planets, ...(view.known_planets ?? [])].find(
          (p) => p.id === selection.id,
        )
      : undefined;
  const selectedFleet =
    selection?.kind === "fleet"
      ? [...view.my_fleets, ...view.scanned_fleets].find((f) => f.id === selection.id)
      : undefined;
  const replayBattle =
    state.replayBattleId != null
      ? (view.battles ?? []).find((b) => b.id === state.replayBattleId)
      : undefined;

  return (
    <div className="game-screen">
      <TurnBar
        session={session}
        onLeave={onLeave}
        onOpenDesigner={() => setDesignerOpen(true)}
      />
      {designerOpen && (
        <ShipDesigner session={session} onClose={() => setDesignerOpen(false)} />
      )}
      {replayBattle && (
        <BattleVCR
          battle={replayBattle}
          view={view}
          onClose={() => dispatch({ type: "close_replay" })}
        />
      )}
      {isMobile ? (
        <MobileGameShell
          view={view}
          selectedPlanet={selectedPlanet}
          selectedFleet={selectedFleet}
        />
      ) : (
        <div className="game-body">
          <StarMapCanvas />
          <aside className="sidebar">
            {selectedPlanet && <PlanetPanel planet={selectedPlanet} />}
            {selectedFleet && <FleetPanel fleet={selectedFleet} />}
            {!selectedPlanet && !selectedFleet && (
              <div className="panel muted">
                Click a planet or fleet on the map to select it.
              </div>
            )}
            <ResearchPanel view={view} />
            <ScorePanel view={view} />
            <RelationsPanel view={view} />
            <MessagesPanel view={view} />
          </aside>
        </div>
      )}
    </div>
  );
}
