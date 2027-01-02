import { useEffect, useState, type FormEvent } from "react";
import { State } from "../components/Card";
import { LangToggle } from "../components/LangToggle";
import { api } from "../lib/api";
import { t, type MessageKey } from "../lib/i18n";
import { useApi } from "../lib/useApi";
import { useTitle } from "../lib/useTitle";

const SSO_ERRORS: Record<string, MessageKey> = {
  not_invited: "landing.login.error.notInvited",
  expired: "landing.login.error.expired",
  cancelled: "landing.login.error.cancelled",
  unavailable: "landing.login.error.unavailable",
};

/** Reason from the single sign-on redirect, taken out of the address bar so a reload does not repeat it. */
function takeSsoError(): string | null {
  const reason = new URLSearchParams(window.location.search).get("login_error");
  if (!reason) return null;
  window.history.replaceState(null, "", window.location.pathname);
  return t(SSO_ERRORS[reason] ?? "landing.login.error.failed");
}

export function Login({ onLogin }: { onLogin: () => void }) {
  useTitle(t("landing.login.title"));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ssoError, setSsoError] = useState<string | null>(null);
  const methods = useApi<{ sso: boolean; password: boolean }>("/api/auth/methods");

  useEffect(() => {
    const problem = takeSsoError();
    if (problem) setSsoError(problem);
  }, []);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
      onLogin();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <div className="card login-card">
        <div className="login-head">
          <h1>Honle Health</h1>
          <LangToggle />
        </div>
        <State error={methods.error} loading={!methods.data && !methods.error} onRetry={methods.reload} />
        {ssoError && (
          <p className="state error" role="alert">
            {ssoError}
          </p>
        )}
        {methods.data?.sso && (
          <button className="primary" onClick={() => window.location.assign("/api/auth/login/sso")}>
            {t("landing.login.sso")}
          </button>
        )}
        {methods.data?.password && (
          <form className="login-form" onSubmit={submit}>
            {methods.data.sso && <p className="muted small">{t("landing.login.orPassword")}</p>}
            <label>
              {t("landing.login.username")}
              <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
            </label>
            <label>
              {t("landing.login.password")}
              <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </label>
            {error && (
              <p className="state error" role="alert">
                {error}
              </p>
            )}
            <button className={methods.data.sso ? undefined : "primary"} disabled={busy}>
              {busy ? t("landing.login.signingIn") : t("landing.login.title")}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
