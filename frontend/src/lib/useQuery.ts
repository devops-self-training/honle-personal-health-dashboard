import { useSearchParams } from "react-router-dom";

type Patch = Record<string, string | number | null>;

/**
 * View settings (range, filters, page) kept in the URL, so reload, bookmarks and Back restore the view.
 * `update` changes several at once; null removes one. It replaces the history entry, so Back leaves the page.
 * Each page keeps its own default range, and ranges do not carry over between pages.
 */
export function useQuery() {
  const [params, setParams] = useSearchParams();

  function update(patch: Patch) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, String(v));
    }
    setParams(next, { replace: true });
  }

  /** A whole number from the URL, or the fallback when it is missing or not allowed. */
  function int(key: string, fallback: number, allowed: (n: number) => boolean): number {
    const raw = params.get(key);
    const n = raw && /^\d+$/.test(raw) ? Number(raw) : NaN;
    return Number.isSafeInteger(n) && allowed(n) ? n : fallback;
  }

  return { params, update, int };
}
