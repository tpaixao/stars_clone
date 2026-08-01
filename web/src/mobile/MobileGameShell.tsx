// Phone layout: the map fills the screen, the panels live in a bottom sheet
// driven by a tab bar. The panel components themselves are reused unchanged —
// only their container differs from desktop.

import { useEffect, useRef, useState } from "react";
import type { FleetView, PlanetView, PlayerView } from "../api/client";
import { StarMapCanvas } from "../map/StarMapCanvas";
import { FleetPanel } from "../panels/FleetPanel";
import { MessagesPanel } from "../panels/MessagesPanel";
import { PlanetPanel } from "../panels/PlanetPanel";
import { RelationsPanel } from "../panels/RelationsPanel";
import { ResearchPanel } from "../panels/ResearchPanel";
import { ScorePanel } from "../panels/ScorePanel";
import { useGameState } from "../state/gameStore";
import { BottomSheet, type SheetSnap } from "./BottomSheet";
import { MobileTabBar, type MobileTab } from "./MobileTabBar";

export function MobileGameShell({
  view,
  selectedPlanet,
  selectedFleet,
}: {
  view: PlayerView;
  selectedPlanet?: PlanetView;
  selectedFleet?: FleetView;
}) {
  const { selection, targetingFleetId, centerOn } = useGameState();
  const [tab, setTab] = useState<MobileTab>("selection");
  const [snap, setSnap] = useState<SheetSnap>("half");
  // Turn whose messages the player has already opened — drives the badge.
  const [seenTurn, setSeenTurn] = useState<number | null>(null);

  // Picking something on the map should show it without hiding the map.
  const selectionKey = selection ? `${selection.kind}:${selection.id}` : null;
  const prevSelectionKey = useRef(selectionKey);
  useEffect(() => {
    if (selectionKey && selectionKey !== prevSelectionKey.current) {
      setTab("selection");
      setSnap((s) => (s === "peek" ? "half" : s));
    }
    prevSelectionKey.current = selectionKey;
  }, [selectionKey]);

  // Plotting a route, or recentering on an event, needs the map clear.
  useEffect(() => {
    if (targetingFleetId != null) setSnap("peek");
  }, [targetingFleetId]);
  useEffect(() => {
    if (centerOn) setSnap("peek");
  }, [centerOn]);

  useEffect(() => {
    if (tab === "messages") setSeenTurn(view.turn);
  }, [tab, view.turn]);

  const unread =
    seenTurn === view.turn
      ? 0
      : view.events.length + (view.order_results ?? []).filter((r) => !r.success).length;

  const selectionTitle = selectedPlanet
    ? selectedPlanet.name
    : selectedFleet
      ? selectedFleet.name
      : "Nothing selected";
  const title = {
    selection: selectionTitle,
    research: "Research",
    empire: "Empire",
    messages: `Messages — turn ${view.turn}`,
  }[tab];

  return (
    <div className="game-body mobile-body">
      {/* The stage is the sheet's containing block, so "full" stops at the
          tab bar instead of sliding underneath it. */}
      <div className="mobile-stage">
        <StarMapCanvas />
        <BottomSheet snap={snap} onSnapChange={setSnap} header={title}>
          {tab === "selection" &&
            (selectedPlanet ? (
              <PlanetPanel planet={selectedPlanet} />
            ) : selectedFleet ? (
              <FleetPanel fleet={selectedFleet} />
            ) : (
              <div className="panel muted">
                Tap a planet or fleet on the map to select it.
              </div>
            ))}
          {tab === "research" && <ResearchPanel view={view} />}
          {tab === "empire" && (
            <>
              <ScorePanel view={view} />
              <RelationsPanel view={view} />
            </>
          )}
          {tab === "messages" && <MessagesPanel view={view} />}
        </BottomSheet>
      </div>
      <MobileTabBar tab={tab} onTab={setTab} unread={unread} />
    </div>
  );
}
