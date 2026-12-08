import { useCallback, useEffect, useRef } from "react";

/**
 * Hook that provides an AbortController signal for cancelling in-flight requests
 * when the component unmounts. Returns a factory that creates a fresh signal
 * per request (auto-cancels the previous one).
 *
 * Usage:
 *   const getSignal = useAbortOnUnmount();
 *   const data = await sendQuery({ question, signal: getSignal() });
 */
export function useAbortOnUnmount() {
  const controllerRef = useRef(null);

  // Cancel any in-flight request on unmount
  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  const getSignal = useCallback(() => {
    // Abort previous request if still pending
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    return controller.signal;
  }, []);

  return getSignal;
}
