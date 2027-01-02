import { useState } from "react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { useMe } from "../lib/me";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import type { AiStatus } from "../lib/useAi";
import { Card, State } from "./Card";
import { Note } from "./Note";

/** Consent for reviews that send health data to Cloudflare. Hidden when the server has no Workers AI. */
export function AiReviewsCard() {
  const { data: ai, error, reload } = useApi<AiStatus>("/api/claude/ai");
  const { busy, message, run } = useAction();
  if (!error && !ai?.available) return null;

  const save = (on: boolean) =>
    run(() => api("/api/account", { method: "PUT", body: JSON.stringify({ ai_reviews_enabled: on }) }), on ? t("settings.ai.on") : t("settings.ai.off")).then(reload);

  return (
    <Card title={t("settings.ai.title")}>
      <State error={error} onRetry={reload} />
      {ai && (
        <label className="inline">
          <input type="checkbox" checked={ai.enabled} disabled={busy} onChange={(e) => save(e.target.checked)} />
          <span>{t("settings.ai.consent")}</span>
        </label>
      )}
      <p className="muted small">{t("settings.ai.intro")}</p>
      <Note message={message} />
    </Card>
  );
}

export function AccountCard() {
  const me = useMe();
  const [email, setEmail] = useState("");
  const { busy, message, run } = useAction();

  async function remove() {
    if (!window.confirm(t("settings.account.confirmDelete"))) return;
    const ok = await run(() => api("/api/account/delete", { method: "POST", body: JSON.stringify({ email }) }), t("settings.account.deleted"));
    if (ok) window.dispatchEvent(new Event("auth:logout"));
  }

  return (
    <Card title={t("settings.account.title")}>
      <p>
        {t("settings.account.signedInAs")} <b>{me.email}</b>
        {me.role === "admin" && <span className="muted">{t("settings.account.admin")}</span>}
      </p>
      <details>
        <summary className="muted small">{t("settings.account.deleteMine")}</summary>
        <p className="small">{t("settings.account.deleteIntro")}</p>
        <div className="btn-row">
          <input type="email" aria-label={t("settings.account.emailAria")} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
          <button className="danger" disabled={busy || email.trim().toLowerCase() !== me.email} onClick={remove}>
            {t("settings.account.deleteButton")}
          </button>
        </div>
        <Note message={message} />
      </details>
    </Card>
  );
}
