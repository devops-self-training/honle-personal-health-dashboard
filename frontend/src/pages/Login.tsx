import { useEffect, useState, type FormEvent } from "react";
import { State } from "../components/Card";
import { api } from "../lib/api";
import { useApi } from "../lib/useApi";
import { useTitle } from "../lib/useTitle";

const SSO_ERRORS: Record<string, string> = {
  not_invited: "This account has no access. Ask the admin to invite your email address, and check that it is verified.",
  expired: "The sign-in took too long. Try again.",
  cancelled: "The sign-in was cancelled.",
  unavailable: "The sign-in service cannot be reached. Try again later.",
};

/** Reason from the single sign-on redirect, taken out of the address bar so a reload does not repeat it. */
function takeSsoError(): string | null {
  const reason = new URLSearchParams(window.location.search).get("login_error");
  if (!reason) return null;
  window.history.replaceState(null, "", window.location.pathname);
  return SSO_ERRORS[reason] ?? "The sign-in failed. Try again.";
}

export function Login({ onLogin }: { onLogin: () => void }) {
  useTitle("Sign in");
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
        <h1>Garmin Dashboard</h1>
        <State error={methods.error} loading={!methods.data && !methods.error} onRetry={methods.reload} />
        {ssoError && (
          <p className="state error" role="alert">
            {ssoError}
          </p>
        )}
        {methods.data?.sso && (
          <button className="primary" onClick={() => window.location.assign("/api/auth/login/sso")}>
            Sign in with SSO
          </button>
        )}
        {methods.data?.password && (
          <form className="login-form" onSubmit={submit}>
            {methods.data.sso && <p className="muted small">Or use the admin password:</p>}
            <label>
              Username
              <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
            </label>
            <label>
              Password
              <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </label>
            {error && (
              <p className="state error" role="alert">
                {error}
              </p>
            )}
            <button className={methods.data.sso ? undefined : "primary"} disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </form>
        )}
      </div>
    </main>
  );
}
