import { useState } from "react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";

/**
 * Copies a ready-made review prompt with the data, then opens claude.ai in a new tab.
 * Uses the user's own Claude login; nothing is sent to Claude by this app.
 */
export function CopyForClaude({ path, label = t("dashboard.claude.review") }: { path: string; label?: string }) {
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
      <button onClick={run} disabled={state === "busy"} title={t("dashboard.claude.hint")}>
        {state === "busy" ? t("dashboard.claude.preparing") : label}
      </button>
      {state === "copied" && <span className="muted small">{t("dashboard.claude.copied")}</span>}
      {state === "error" && !fallback && <span className="state error small">{t("dashboard.claude.failed")}</span>}
      {fallback && (
        <textarea className="token" readOnly rows={6} value={fallback} onFocus={(e) => e.currentTarget.select()} aria-label={t("dashboard.claude.promptAria")} />
      )}
    </span>
  );
}
