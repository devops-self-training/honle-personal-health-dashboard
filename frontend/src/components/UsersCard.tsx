import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import { useMe, type Me } from "../lib/me";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { Card, State } from "./Card";
import { Note } from "./Note";

type User = Pick<Me, "id" | "email" | "name" | "role"> & { active: boolean; created_at: string; last_login_at: string | null };

/** Admins invite and remove users here. They never see anyone's health data. */
export function UsersCard() {
  const me = useMe();
  const { data: users, error, reload } = useApi<User[]>("/api/users");
  const [email, setEmail] = useState("");
  const { busy, message, run } = useAction();

  async function invite(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() => api("/api/users", { method: "POST", body: JSON.stringify({ email }) }), `${email.trim()} can now sign in. No email is sent, so tell them yourself.`);
    if (ok) setEmail("");
    reload();
  }

  const change = (user: User, body: Partial<User>, done: string) =>
    run(() => api(`/api/users/${user.id}`, { method: "PATCH", body: JSON.stringify(body) }), done).then(reload);

  const remove = (user: User) => {
    if (!window.confirm(`Delete ${user.email} and all their health data? This cannot be undone.`)) return;
    run(() => api(`/api/users/${user.id}`, { method: "DELETE" }), `${user.email} deleted.`).then(reload);
  };

  return (
    <Card title="Users">
      <p className="muted small">Only people listed here can sign in. Each person sees only their own data, and admins cannot see the data of others.</p>
      <form className="btn-row" onSubmit={invite}>
        <input type="email" aria-label="Email to invite" placeholder="name@example.com" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <button className="primary" disabled={busy}>
          Invite
        </button>
      </form>
      <Note message={message} />
      <State error={error} loading={!users && !error} onRetry={reload} />
      {users && (
        <div className="scroll-x">
          <table className="table small">
            <thead>
              <tr>
                <th>Email</th>
                <th>Role</th>
                <th>Last sign-in</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>
                    {u.email}
                    {u.name && <span className="muted"> · {u.name}</span>}
                    {!u.active && <span className="muted"> · disabled</span>}
                  </td>
                  <td>{u.role}</td>
                  <td>{u.last_login_at ? fmt.dateTime(u.last_login_at + "Z") : "never"}</td>
                  <td>
                    {u.id === me.id ? (
                      <span className="muted">you</span>
                    ) : (
                      <span className="btn-row">
                        <button
                          className="link"
                          disabled={busy}
                          onClick={() => change(u, { role: u.role === "admin" ? "member" : "admin" }, `${u.email} is now ${u.role === "admin" ? "a member" : "an admin"}.`)}
                        >
                          {u.role === "admin" ? "Make member" : "Make admin"}
                        </button>
                        <button className="link" disabled={busy} onClick={() => change(u, { active: !u.active }, `${u.email} ${u.active ? "disabled" : "enabled"}.`)}>
                          {u.active ? "Disable" : "Enable"}
                        </button>
                        <button className="link danger" disabled={busy} onClick={() => remove(u)}>
                          Delete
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
