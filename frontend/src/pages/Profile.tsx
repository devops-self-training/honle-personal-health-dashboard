import { AccountCard } from "../components/AccountCards";
import { Avatar } from "../components/Avatar";
import { Card, State } from "../components/Card";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import type { Me } from "../lib/me";
import { useApi } from "../lib/useApi";
import { useTitle } from "../lib/useTitle";

type Account = Pick<Me, "id" | "email" | "name" | "role" | "avatar"> & {
  created_at: string;
  last_login_at: string | null;
  identities: { issuer: string; linked_at: string }[];
};

// The server stores UTC without a zone.
const utc = (d: string | null) => (d ? fmt.dateTime(d + "Z") : "never");

function host(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

export function Profile() {
  useTitle("Profile");
  const { data, error, reload } = useApi<Account>("/api/account");

  async function signOut() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    window.dispatchEvent(new Event("auth:logout"));
  }

  async function signOutEverywhere() {
    if (!window.confirm("Sign out on every device?")) return;
    await api("/api/account/sign-out-everywhere", { method: "POST" }).catch(() => undefined);
    window.dispatchEvent(new Event("auth:logout"));
  }

  return (
    <>
      <div className="page-head">
        <h1>Profile</h1>
        {/* The nav bar has no room for it on phones. */}
        <button className="profile-signout" onClick={signOut}>
          Sign out
        </button>
      </div>
      <Card>
        <State error={error} loading={!data && !error} onRetry={reload} />
        {data && (
          <div className="profile">
            <Avatar user={data} size={88} />
            <div className="profile-text">
              <h2>{data.name || data.email}</h2>
              {data.name && <p className="muted">{data.email}</p>}
              <p className="muted small">
                {data.role === "admin" ? "Admin" : "Member"} · joined {fmt.date(data.created_at + "Z")} · last sign-in {utc(data.last_login_at)}
              </p>
            </div>
          </div>
        )}
      </Card>
      {data && (
        <Card title="Sign-in">
          {data.identities.length ? (
            <ul className="plain-list small">
              {data.identities.map((i) => (
                <li key={i.issuer + i.linked_at}>
                  Single sign-on through <b>{host(i.issuer)}</b> <span className="muted">· linked {utc(i.linked_at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="small">Password sign-in only. Single sign-on links itself the first time you use it.</p>
          )}
          <div className="btn-row">
            <button onClick={signOutEverywhere}>Sign out everywhere</button>
            <span className="muted small">Ends your sessions on every device, also ones you no longer have.</span>
          </div>
          <p className="muted small">
            Your name and picture come from your sign-in account, such as GitHub, and are updated each time you sign in. To change them, change them there.
          </p>
        </Card>
      )}
      <AccountCard />
    </>
  );
}
