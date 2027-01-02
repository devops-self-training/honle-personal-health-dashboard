import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import { useMe, type Me } from "../lib/me";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { Card, State } from "./Card";
import { Note } from "./Note";

const ROLE: Record<string, MessageKey> = { admin: "settings.role.admin", member: "settings.role.member" };

type User = Pick<Me, "id" | "email" | "name" | "role"> & { active: boolean; created_at: string; last_login_at: string | null };

/** Admins invite and remove users here. They never see anyone's health data. */
export function UsersCard() {
  const me = useMe();
  const { data: users, error, reload } = useApi<User[]>("/api/users");
  const [email, setEmail] = useState("");
  const { busy, message, run } = useAction();

  async function invite(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() => api("/api/users", { method: "POST", body: JSON.stringify({ email }) }), t("settings.users.invited", { email: email.trim() }));
    if (ok) setEmail("");
    reload();
  }

  const change = (user: User, body: Partial<User>, done: string) =>
    run(() => api(`/api/users/${user.id}`, { method: "PATCH", body: JSON.stringify(body) }), done).then(reload);

  const remove = (user: User) => {
    if (!window.confirm(t("settings.users.confirmDelete", { email: user.email }))) return;
    void run(() => api(`/api/users/${user.id}`, { method: "DELETE" }), t("settings.users.deleted", { email: user.email })).then(reload);
  };

  return (
    <Card title={t("settings.users.title")}>
      <p className="muted small">{t("settings.users.intro")}</p>
      <form className="btn-row" onSubmit={invite}>
        <input type="email" aria-label={t("settings.users.emailAria")} placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <button className="primary" disabled={busy}>
          {t("settings.users.invite")}
        </button>
      </form>
      <Note message={message} />
      <State error={error} loading={!users && !error} onRetry={reload} />
      {users && (
        <div className="scroll-x">
          <table className="table small">
            <thead>
              <tr>
                <th>{t("settings.users.email")}</th>
                <th>{t("settings.users.role")}</th>
                <th>{t("settings.users.lastSignIn")}</th>
                <th>{t("settings.users.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>
                    {u.email}
                    {u.name && <span className="muted"> · {u.name}</span>}
                    {!u.active && <span className="muted">{t("settings.users.disabled")}</span>}
                  </td>
                  <td>{ROLE[u.role] ? t(ROLE[u.role]) : u.role}</td>
                  <td>{u.last_login_at ? fmt.dateTime(u.last_login_at + "Z") : t("settings.users.never")}</td>
                  <td>
                    {u.id === me.id ? (
                      <span className="muted">{t("settings.users.you")}</span>
                    ) : (
                      <span className="btn-row">
                        <button
                          className="link"
                          disabled={busy}
                          onClick={() => change(u, { role: u.role === "admin" ? "member" : "admin" }, t(u.role === "admin" ? "settings.users.nowMember" : "settings.users.nowAdmin", { email: u.email }))}
                        >
                          {u.role === "admin" ? t("settings.users.makeMember") : t("settings.users.makeAdmin")}
                        </button>
                        <button className="link" disabled={busy} onClick={() => change(u, { active: !u.active }, t(u.active ? "settings.users.wasDisabled" : "settings.users.wasEnabled", { email: u.email }))}>
                          {u.active ? t("settings.users.disable") : t("settings.users.enable")}
                        </button>
                        <button className="link danger" disabled={busy} onClick={() => remove(u)}>
                          {t("settings.users.delete")}
                        </button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
