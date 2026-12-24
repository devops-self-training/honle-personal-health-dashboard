import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

export function useApi<T>(path: string | null) {
  // Kept together, so callers can tell which request the data on screen belongs to.
  const [loaded, setLoaded] = useState<{ path: string; data: T } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(path !== null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api<T>(path)
      .then((data) => !cancelled && setLoaded({ path, data }))
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
        // Data for another range or filter must not stay on screen under the new one.
        setLoaded((l) => (l?.path === path ? l : null));
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const data = loaded ? loaded.data : null;
  /** False while `data` still belongs to the previous path. */
  const fresh = loaded !== null && loaded.path === path;
  /** Props for <State>: placeholders on first load, a hint on refresh, and Retry on failure. */
  const state = { loading: loading && !loaded, refreshing: loading && !!loaded, error, onRetry: reload };
  return { data, error, loading, fresh, reload, state };
}
