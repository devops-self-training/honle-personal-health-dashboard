import { AccountCard } from "../components/AccountCards";
import { Avatar } from "../components/Avatar";
import { Card, State } from "../components/Card";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { t } from "../lib/i18n";
import type { Me } from "../lib/me";
import { useApi } from "../lib/useApi";
import { useTitle } from "../lib/useTitle";

type Account = Pick<Me, "id" | "email" | "name" | "role" | "avatar"> & {
  created_at: string;
  last_login_at: string | null;
  identities: { issuer: string; linked_at: string }[];
};

// The server stores UTC without a zone.
const utc = (d: string | null) => (d ? fmt.dateTime(d + "Z") : t("settings.profile.never"));

function host(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

export function Profile() {
  useTitle(t("settings.profile.title"));
  const { data, error, reload } = useApi<Account>("/api/account");

  async function signOut() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    window.dispatchEvent(new Event("auth:logout"));
  }

  async function signOutEverywhere() {
    if (!window.confirm(t("settings.profile.confirmSignOutAll"))) return;
    await api("/api/account/sign-out-everywhere", { method: "POST" }).catch(() => undefined);
    window.dispatchEvent(new Event("auth:logout"));
  }

  return (
    <>
      <div className="page-head">
        <h1>{t("settings.profile.title")}</h1>
        {/* The nav bar has no room for it on phones. */}
        <button className="profile-signout" onClick={signOut}>
          {t("settings.profile.signOut")}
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
                {t("settings.profile.meta", {
                  role: data.role === "admin" ? t("settings.profile.admin") : t("settings.profile.member"),
                  joined: fmt.date(data.created_at + "Z"),
                  last: utc(data.last_login_at),
                })}
              </p>
            </div>
          </div>
        )}
      </Card>
      {data && (
        <Card title={t("settings.profile.signIn")}>
          {data.identities.length ? (
            <ul className="plain-list small">
              {data.identities.map((i) => (
                <li key={i.issuer + i.linked_at}>
                  {t("settings.profile.sso")} <b>{host(i.issuer)}</b> <span className="muted">{t("settings.profile.linked", { date: utc(i.linked_at) })}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="small">{t("settings.profile.passwordOnly")}</p>
          )}
          <div className="btn-row">
            <button onClick={signOutEverywhere}>{t("settings.profile.signOutAll")}</button>
            <span className="muted small">{t("settings.profile.signOutAllHint")}</span>
          </div>
          <p className="muted small">{t("settings.profile.nameSource")}</p>
        </Card>
      )}
      <AccountCard />
    </>
  );
}
