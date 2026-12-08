import React from "react";
import { useNetworkStatus } from "../../services/useNetworkStatus";

/**
 * A slim banner that appears at the top when the user loses network connectivity.
 */
export default function OfflineBanner() {
  const isOnline = useNetworkStatus();

  if (isOnline) return null;

  return (
    <div className="fixed top-0 left-0 right-0 z-[9999] bg-yellow-600 text-white text-center text-sm py-1.5 px-4 shadow-md">
      You are offline. Some features may be unavailable.
    </div>
  );
}
