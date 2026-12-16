import { useState } from "react";
import { api } from "../lib/api";

/**
 * Copies a ready-made review prompt with the data, then opens claude.ai in a new tab.
 * Uses the user's own Claude login; nothing is sent to Claude by this app.
 */
export function CopyForClaude({ path, label = "Review with Claude" }: { path: string; label?: string }) {
  const [state, setState] = useState<"idle" | "busy" | "copied" | "error">("idle");
  const [fallback, setFallback] = useState<string | null>(null);

  async function run() {
    setState("busy");
    setFallback(null);
    // Open the tab now, inside the click, so popup blockers allow it.
    const tab = window.open("https://claude.ai/new", "_blank", "noopener");
    try {
      const { text } = await api<{ text: string }>(path);
      try {
        await navigator.clipboard.writeText(text);
        setState("copied");
      } catch {
        setFallback(text); // Clipboard blocked (e.g. plain http): show text to copy by hand.
        setState("error");
      }
    } catch {
      tab?.close();
      setState("error");
    }
  }

  return (
    <span className="claude-copy">
      <button onClick={run} disabled={state === "busy"} title="Copies your data and a review prompt, then opens claude.ai">
        {state === "busy" ? "Preparing…" : label}
      </button>
      {state === "copied" && <span className="muted small">Copied. Paste it into the claude.ai tab.</span>}
      {state === "error" && !fallback && <span className="state error small">Could not prepare the data.</span>}
      {fallback && (
        <textarea className="token" readOnly rows={6} value={fallback} onFocus={(e) => e.currentTarget.select()} aria-label="Prompt to copy" />
      )}
    </span>
  );
}
