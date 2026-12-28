import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { AccountCard, AiReviewsCard } from "../components/AccountCards";
import { UsersCard } from "../components/UsersCard";
import { api } from "../lib/api";
import { fmt } from "../lib/format";
import type { Job } from "../lib/types";
import { useMe } from "../lib/me";
import { useAction } from "../lib/useAction";
import { useApi } from "../lib/useApi";
import { uploadForImport } from "../lib/upload";
import { useTitle } from "../lib/useTitle";

type GarminStatus = {
  configured: boolean;
  connected: boolean;
  garmin_user_id: string | null;
  permissions: string[] | null;
  /** Only for admins. */
  portal: { redirect_uri: string; webhooks: Record<string, string>; payload_counts: Record<string, number>; payload_errors: number } | null;
};

const SETTING_LABELS: Record<string, [string, string]> = {
  sleep_target_h: ["Sleep target", "hours"],
  max_hr: ["Max heart rate", "bpm"],
  resting_hr: ["Resting heart rate", "bpm"],
  backfill_days: ["Garmin backfill history", "days"],
  steps_goal: ["Daily steps goal", "steps"],
  week_intensity_goal_min: ["Weekly intensity goal", "minutes"],
  run_goal_km: ["Run distance goal", "km"],
  week_goal_km: ["Weekly distance goal", "km"],
};

function SyncProgress({ poke }: { poke: number }) {
  const { data, reload } = useApi<Job[]>("/api/jobs");
  const job = data?.find((j) => j.kind === "sync");
  const active = job && (job.status === "queued" || job.status === "running");

  useEffect(() => {
    reload();
  }, [poke, reload]);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [active, reload]);

  if (!job || (!active && poke === 0)) return null;
  const pct = job.status === "done" ? 100 : (job.progress ?? 0);
  return (
    <div className="sync-progress" aria-live="polite">
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
        <span className={job.status} style={{ width: `${pct}%` }} />
      </div>
      <div className="small">
        <b className={`status ${job.status}`}>{active ? `${Math.round(pct)}%` : job.status}</b> <span className="muted">{job.detail}</span>
      </div>
    </div>
  );
}

function PersonalApiCard() {
  const { data: s, error, reload } = useApi<{ has_key: boolean; last_sync: string | null }>("/api/personal/status");
  const [key, setKey] = useState("");
  const [days, setDays] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Message | null>(null);
  const [poke, setPoke] = useState(0);

  async function run(fn: () => Promise<unknown>, done: string) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ text: done });
      reload();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  const save = () =>
    run(async () => {
      await api("/api/personal/key", { method: "PUT", body: JSON.stringify({ api_key: key.trim() }) });
      setKey("");
    }, "Key verified with Garmin and saved.");
  const remove = () => {
    if (window.confirm("Remove the saved Garmin API key? Stored data stays.")) run(() => api("/api/personal/key", { method: "DELETE" }), "Key removed.");
  };
  const sync = () =>
    run(
      () => api("/api/personal/sync", { method: "POST", body: JSON.stringify({ days: days ? +days : null }) }),
      "Sync started.",
    ).then(() => setPoke((n) => n + 1));

  return (
    <Card title="Garmin Personal API key">
      <p className="muted small">
        Create a key in Garmin Connect on the web (Personal API settings) and paste it here. It is checked with Garmin, then stored encrypted and
        never shown again. Read-only access.
      </p>
      <State error={error} loading={!s && !error} onRetry={reload} />
      {s && (
        <p>
          Status: <b>{s.has_key ? "Key saved" : "No key"}</b>
          {s.last_sync && <span className="muted"> · last sync {fmt.date(s.last_sync)}</span>}
        </p>
      )}
      <div className="btn-row">
        <input
          className="key-input"
          type="password"
          aria-label="Garmin Personal API key"
          placeholder="GCDC_..."
          value={key}
          onChange={(e) => setKey(e.target.value)}
          autoComplete="off"
          spellCheck={false}
        />
        <button className="primary" disabled={busy || key.trim().length < 10} onClick={save}>
          {s?.has_key ? "Replace key" : "Save key"}
        </button>
        {s?.has_key && (
          <button className="danger" disabled={busy} onClick={remove}>
            Remove key
          </button>
        )}
      </div>
      {s?.has_key && (
        <div className="btn-row">
          <button className="primary" disabled={busy} onClick={sync}>
            Sync now
          </button>
          <label className="inline">
            Days back
            <input type="number" min={1} max={3650} placeholder={s.last_sync ? "since last" : "30"} value={days} onChange={(e) => setDays(e.target.value)} />
          </label>
        </div>
      )}
      <Note message={msg} />
      <SyncProgress poke={poke} />
    </Card>
  );
}

function PortalSetup({ portal }: { portal: NonNullable<GarminStatus["portal"]> }) {
  const [open, setOpen] = useState(false);
  const counts = Object.entries(portal.payload_counts);
  const webhooks = Object.entries(portal.webhooks);
  return (
    <>
      {counts.length > 0 && <p className="muted small">Received for all users: {counts.map(([k, v]) => `${k} ${v}`).join(" · ")}</p>}
      <button className="link" onClick={() => setOpen(!open)}>
        {open ? "Hide" : "Show"} Garmin portal setup values
      </button>
      {open && (
        <div className="hooks">
          <p className="small">
            Redirect URL: <code>{portal.redirect_uri}</code>
          </p>
          <p className="small">Push endpoint URLs (keep them private, they contain your webhook secret):</p>
          <ul className="small">
            {webhooks.map(([k, v]) => (
              <li key={k}>
                <b>{k}</b>: <code>{v}</code>
              </li>
            ))}
          </ul>
          {!webhooks.length && <p className="state error">WEBHOOK_SECRET is not set in .env.</p>}
        </div>
      )}
    </>
  );
}

function GarminCard() {
  const { data: s, error, reload } = useApi<GarminStatus>("/api/garmin/status");
  const [msg, setMsg] = useState<Message | null>(null);
  const [params] = useSearchParams();

  async function act(path: string, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return;
    setMsg(null);
    try {
      const r = await api<{ url?: string; queued?: number }>(path, { method: "POST" });
      if (r.url) window.location.href = r.url;
      else setMsg({ text: r.queued != null ? `Queued ${r.queued} payloads` : "Done" });
      reload();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    }
  }

  const flash = params.get("garmin");
  return (
    <Card title="Garmin Connect API (official, needs developer approval)">
      {flash === "connected" && <p className="state ok">Garmin account connected. Start a backfill to load history.</p>}
      {flash === "error" && <p className="state error">Garmin connection failed ({params.get("reason")}).</p>}
      <State error={error} loading={!s && !error} onRetry={reload} />
      {s && (
        <>
          <p>
            Status: <b>{s.connected ? `Connected (user ${s.garmin_user_id})` : "Not connected"}</b>
            {!s.configured && <span className="muted"> · {s.portal ? "Set GARMIN_CLIENT_ID and GARMIN_CLIENT_SECRET in .env first." : "Not available on this server yet."}</span>}
          </p>
          <div className="btn-row">
            {!s.connected && (
              <button className="primary" disabled={!s.configured} onClick={() => act("/api/garmin/connect")}>
                Connect Garmin
              </button>
            )}
            {s.connected && <button onClick={() => act("/api/garmin/backfill")}>Request history backfill</button>}
            {s.portal && s.portal.payload_errors > 0 && <button onClick={() => act("/api/garmin/replay")}>Retry {s.portal.payload_errors} failed payloads</button>}
            {s.connected && (
              <button className="danger" onClick={() => act("/api/garmin/disconnect", "Disconnect Garmin? New data stops arriving. Stored data stays.")}>
                Disconnect
              </button>
            )}
          </div>
          <Note message={msg} />
          {s.portal && <PortalSetup portal={s.portal} />}
        </>
      )}
    </Card>
  );
}

function ImportCard() {
  const jobs = useApi<Job[]>("/api/jobs");
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Message | null>(null);
  const [percent, setPercent] = useState<number | null>(null);
  const reloadJobs = jobs.reload;
  const running = jobs.data?.some((j) => j.status === "queued" || j.status === "running");

  useEffect(() => {
    if (!running) return;
    const t = setInterval(reloadJobs, 3000);
    return () => clearInterval(t);
  }, [running, reloadJobs]);

  async function upload() {
    const files = Array.from(fileRef.current?.files ?? []);
    if (!files.length) return;
    setBusy(true);
    setMsg(null);
    try {
      for (const f of files) {
        setPercent(null);
        await uploadForImport(f, setPercent);
      }
      setMsg({ text: `Uploaded ${files.length} file(s). Import runs in the background.` });
      if (fileRef.current) fileRef.current.value = "";
      reloadJobs();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Import files">
      <p className="muted small">
        Upload .fit activity files, or the .zip from Garmin Connect → Account → Data management → Export your data. Works without API access.
      </p>
      <div className="btn-row">
        <input ref={fileRef} type="file" aria-label="Garmin files to import" accept=".fit,.zip" multiple />
        <button className="primary" disabled={busy} onClick={upload}>
          {busy ? `Uploading…${percent === null ? "" : ` ${percent}%`}` : "Upload"}
        </button>
      </div>
      <Note message={msg} />
      <State error={jobs.error} onRetry={reloadJobs} />
      {jobs.data && jobs.data.length > 0 && (
        <div className="scroll-x">
          <table className="table small">
            <thead>
              <tr>
                <th>When</th>
                <th>Job</th>
                <th>Status</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {jobs.data.map((j) => (
                <tr key={j.id}>
                  <td>{fmt.dateTime(j.created_at + "Z")}</td>
                  <td>{j.kind}</td>
                  <td className={`status ${j.status}`}>{j.status}</td>
                  <td>{j.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

const asText = (v: Record<string, number>) => Object.fromEntries(Object.entries(v).map(([k, n]) => [k, String(n)]));

function PreferencesCard() {
  const { data, error, reload } = useApi<Record<string, number>>("/api/settings");
  // Kept as typed, so an emptied field stays empty instead of turning into 0.
  const [values, setValues] = useState<Record<string, string> | null>(null);
  const [msg, setMsg] = useState<Message | null>(null);
  useEffect(() => {
    if (data) setValues(asText(data));
  }, [data]);
  const valid = (k: string) => Number(values?.[k]) > 0 && Number.isFinite(Number(values?.[k]));
  const allValid = Object.keys(SETTING_LABELS).every(valid);

  async function save() {
    try {
      const numbers = Object.fromEntries(Object.keys(SETTING_LABELS).map((k) => [k, Number(values?.[k])]));
      setValues(asText(await api<Record<string, number>>("/api/settings", { method: "PUT", body: JSON.stringify(numbers) })));
      setMsg({ text: "Saved" });
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    }
  }

  return (
    <Card title="Preferences">
      <State error={error} loading={!data && !error} onRetry={reload} />
      {values && (
        <>
          <div className="form-grid">
            {Object.entries(SETTING_LABELS).map(([k, [label, unit]]) => (
              <label key={k}>
                {label} <span className="muted small">({unit})</span>
                <input
                  type="number"
                  step="any"
                  value={values[k] ?? ""}
                  aria-invalid={!valid(k)}
                  onChange={(e) => {
                    setValues({ ...values, [k]: e.target.value });
                    setMsg(null);
                  }}
                />
              </label>
            ))}
          </div>
          <div className="btn-row">
            <button className="primary" disabled={!allValid} onClick={save}>
              Save
            </button>
            {allValid ? <Note message={msg} /> : <Note message={{ text: "Enter a number above 0 in every field.", error: true }} />}
          </div>
        </>
      )}
    </Card>
  );
}

function ClaudeConnectorCard() {
  const { data, error, reload } = useApi<{ enabled: boolean }>("/api/claude/connector");
  const [url, setUrl] = useState<string | null>(null);
  const { busy, message, run } = useAction();

  const create = () => {
    if (data?.enabled && !window.confirm("Create a new URL? The current one stops working, and you must update the connector in claude.ai.")) return;
    run(async () => setUrl((await api<{ url: string }>("/api/claude/connector", { method: "POST" })).url), "Copy the URL now. It is not shown again.").then(reload);
  };
  const remove = () => {
    if (!window.confirm("Turn off the connector? Claude can no longer read your data.")) return;
    setUrl(null);
    run(() => api("/api/claude/connector", { method: "DELETE" }), "Connector turned off.").then(reload);
  };

  return (
    <Card title="Claude connector (claude.ai)">
      <p className="muted small">
        Lets Claude read your Garmin data in your own claude.ai chats, with your normal Claude login. It can also save a review when you ask for that. Ask
        things like "review my last run" or "how was my sleep and recovery this month?".
      </p>
      <State error={error} loading={!data && !error} onRetry={reload} />
      {data && (
        <>
          <p>
            Status: <b>{data.enabled ? "On" : "Off"}</b>
          </p>
          <div className="btn-row">
            <button className={data.enabled ? undefined : "primary"} disabled={busy} onClick={create}>
              {data.enabled ? "Create a new URL" : "Create connector URL"}
            </button>
            {data.enabled && (
              <button className="danger" disabled={busy} onClick={remove}>
                Turn off
              </button>
            )}
          </div>
        </>
      )}
      <Note message={message} />
      {url && (
        <>
          <p className="small">
            <code>{url}</code>
            <br />
            <span className="muted">Anyone with this URL can read your health data. Keep it private.</span>
          </p>
          <ol className="small steps">
            <li>The site must be reachable on a public HTTPS domain (claude.ai cannot reach localhost).</li>
            <li>In claude.ai: Settings → Connectors → Add custom connector.</li>
            <li>Name it "My Garmin", paste the URL, and add it. Leave OAuth fields empty.</li>
            <li>In a chat, enable the connector from the tools menu, then ask for a review.</li>
          </ol>
        </>
      )}
    </Card>
  );
}

export function Settings() {
  useTitle("Settings");
  const me = useMe();
  return (
    <>
      <div className="page-head">
        <h1>Settings</h1>
      </div>
      <PersonalApiCard />
      <ClaudeConnectorCard />
      <ImportCard />
      <GarminCard />
      <PreferencesCard />
      <AiReviewsCard />
      {me.role === "admin" && <UsersCard />}
      <AccountCard />
    </>
  );
}
