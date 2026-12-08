import { useEffect, useSyncExternalStore } from "react";

/**
 * Lightweight hook that tracks browser online/offline status.
 * Shows a toast or banner when the user goes offline.
 *
 * Usage:
 *   const isOnline = useNetworkStatus();
 *   if (!isOnline) return <OfflineBanner />;
 */

function subscribe(callback) {
  window.addEventListener("online", callback);
  window.addEventListener("offline", callback);
  return () => {
    window.removeEventListener("online", callback);
    window.removeEventListener("offline", callback);
  };
}

function getSnapshot() {
  return navigator.onLine;
}

export function useNetworkStatus() {
  return useSyncExternalStore(subscribe, getSnapshot);
}
