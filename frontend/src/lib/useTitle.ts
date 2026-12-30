import { useEffect } from "react";

/** Names the browser tab after the current page. */
export function useTitle(page: string) {
  useEffect(() => {
    document.title = `${page} · Honle Health`;
  }, [page]);
}
