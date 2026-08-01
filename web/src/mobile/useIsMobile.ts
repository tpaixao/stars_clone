// Media-query hooks. The breakpoint here is the one mobile.css keys off —
// keep the two in sync.

import { useSyncExternalStore } from "react";

export const MOBILE_BREAKPOINT_PX = 820;

const MOBILE_QUERY = `(max-width: ${MOBILE_BREAKPOINT_PX}px)`;
const COARSE_QUERY = "(pointer: coarse)";

/**
 * The subscribe/getSnapshot pair must be stable across renders or
 * useSyncExternalStore resubscribes every time, so build them once per query.
 */
function mediaStore(query: string) {
  return {
    subscribe: (onChange: () => void) => {
      const mq = window.matchMedia(query);
      mq.addEventListener("change", onChange);
      return () => mq.removeEventListener("change", onChange);
    },
    getSnapshot: () => window.matchMedia(query).matches,
    getServerSnapshot: () => false, // no window (SSR / tests): assume desktop
  };
}

const mobileStore = mediaStore(MOBILE_QUERY);
const coarseStore = mediaStore(COARSE_QUERY);

/** True on phone-sized viewports — picks the bottom-sheet game shell. */
export function useIsMobile(): boolean {
  return useSyncExternalStore(
    mobileStore.subscribe,
    mobileStore.getSnapshot,
    mobileStore.getServerSnapshot,
  );
}

/** True when the primary pointer is a finger — widens map hit targets. */
export function useCoarsePointer(): boolean {
  return useSyncExternalStore(
    coarseStore.subscribe,
    coarseStore.getSnapshot,
    coarseStore.getServerSnapshot,
  );
}
