import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { Card, State } from "../components/Card";
import { Note, type Message } from "../components/Note";
import { AiReviewsCard } from "../components/AccountCards";
import { UsersCard } from "../components/UsersCard";
import { api } from "../lib/api";
import { t, type MessageKey } from "../lib/i18n";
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

// Label key and unit; the unit is a function so it is read in the current language at render time.
const SETTING_LABELS: Record<string, [MessageKey, () => string]> = {
  sleep_target_h: ["settings.pref.sleep_target_h", () => t("settings.unit.hours")],
  max_hr: ["settings.pref.max_hr", () => "bpm"],
  resting_hr: ["settings.pref.resting_hr", () => "bpm"],
  backfill_days: ["settings.pref.backfill_days", () => t("settings.unit.days")],
  steps_goal: ["settings.pref.steps_goal", () => t("settings.unit.steps")],
  week_intensity_goal_min: ["settings.pref.week_intensity_goal_min", () => t("settings.unit.minutes")],
  run_goal_km: ["settings.pref.run_goal_km", () => "km"],
  week_goal_km: ["settings.pref.week_goal_km", () => "km"],
};

const JOB_STATUS: Record<string, MessageKey> = {
  queued: "settings.job.status.queued",
  running: "settings.job.status.running",
  done: "settings.job.status.done",
  failed: "settings.job.status.failed",
};
const JOB_KIND: Record<string, MessageKey> = {
  sync: "settings.job.kind.sync",
  import: "settings.job.kind.import",
  backfill: "settings.job.kind.backfill",
};
const jobStatus = (s: string) => (JOB_STATUS[s] ? t(JOB_STATUS[s]) : s);
const jobKind = (k: string) => (JOB_KIND[k] ? t(JOB_KIND[k]) : k);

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
        <b className={`status ${job.status}`}>{active ? `${Math.round(pct)}%` : jobStatus(job.status)}</b> <span className="muted">{job.detail}</span>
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
    }, t("settings.personal.saved"));
  const remove = () => {
    if (window.confirm(t("settings.personal.confirmRemove"))) void run(() => api("/api/personal/key", { method: "DELETE" }), t("settings.personal.removed"));
  };
  const sync = () =>
    run(
      () => api("/api/personal/sync", { method: "POST", body: JSON.stringify({ days: days ? +days : null }) }),
      t("settings.personal.syncStarted"),
    ).then(() => setPoke((n) => n + 1));

  return (
    <Card title={t("settings.personal.title")}>
      <p className="muted small">{t("settings.personal.intro")}</p>
      <State error={error} loading={!s && !error} onRetry={reload} />
      {s && (
        <p>
          {t("settings.status")} <b>{s.has_key ? t("settings.personal.keySaved") : t("settings.personal.noKey")}</b>
          {s.last_sync && <span className="muted">{t("settings.personal.lastSync", { date: fmt.date(s.last_sync) })}</span>}
        </p>
      )}
      <div className="btn-row">
        <input
          className="key-input"
          type="password"
          aria-label={t("settings.personal.keyAria")}
          placeholder="GCDC_..."
          value={key}
          onChange={(e) => setKey(e.target.value)}
          autoComplete="off"
          spellCheck={false}
        />
        <button className="primary" disabled={busy || key.trim().length < 10} onClick={save}>
          {s?.has_key ? t("settings.personal.replace") : t("settings.personal.save")}
        </button>
        {s?.has_key && (
          <button className="danger" disabled={busy} onClick={remove}>
            {t("settings.personal.remove")}
          </button>
        )}
      </div>
      {s?.has_key && (
        <div className="btn-row">
          <button className="primary" disabled={busy} onClick={sync}>
            {t("settings.personal.syncNow")}
          </button>
          <label className="inline">
            {t("settings.personal.daysBack")}
            <input type="number" min={1} max={3650} placeholder={s.last_sync ? t("settings.personal.sinceLast") : "30"} value={days} onChange={(e) => setDays(e.target.value)} />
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
      {counts.length > 0 && <p className="muted small">{t("settings.portal.received", { counts: counts.map(([k, v]) => `${k} ${v}`).join(" · ") })}</p>}
      <button className="link" onClick={() => setOpen(!open)}>
        {open ? t("settings.portal.hide") : t("settings.portal.show")}
      </button>
      {open && (
        <div className="hooks">
          <p className="small">
            {t("settings.portal.redirect")} <code>{portal.redirect_uri}</code>
          </p>
          <p className="small">{t("settings.portal.pushUrls")}</p>
          <ul className="small">
            {webhooks.map(([k, v]) => (
              <li key={k}>
                <b>{k}</b>: <code>{v}</code>
              </li>
            ))}
          </ul>
          {!webhooks.length && <p className="state error">{t("settings.portal.noSecret")}</p>}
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
      else setMsg({ text: r.queued != null ? t("settings.garmin.queued", { n: r.queued }) : t("settings.garmin.done") });
      reload();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    }
  }

  const flash = params.get("garmin");
  return (
    <Card title={t("settings.garmin.title")}>
      {flash === "connected" && <p className="state ok">{t("settings.garmin.connected")}</p>}
      {flash === "error" && <p className="state error">{t("settings.garmin.failed", { reason: params.get("reason") ?? "" })}</p>}
      <State error={error} loading={!s && !error} onRetry={reload} />
      {s && (
        <>
          <p>
            {t("settings.status")} <b>{s.connected ? t("settings.garmin.statusConnected", { id: s.garmin_user_id ?? "" }) : t("settings.garmin.statusNotConnected")}</b>
            {!s.configured && <span className="muted"> · {s.portal ? t("settings.garmin.setEnv") : t("settings.garmin.unavailable")}</span>}
          </p>
          <div className="btn-row">
            {!s.connected && (
              <button className="primary" disabled={!s.configured} onClick={() => act("/api/garmin/connect")}>
                {t("settings.garmin.connect")}
              </button>
            )}
            {s.connected && <button onClick={() => act("/api/garmin/backfill")}>{t("settings.garmin.backfill")}</button>}
            {s.portal && s.portal.payload_errors > 0 && <button onClick={() => act("/api/garmin/replay")}>{t("settings.garmin.retry", { n: s.portal.payload_errors })}</button>}
            {s.connected && (
              <button className="danger" onClick={() => act("/api/garmin/disconnect", t("settings.garmin.confirmDisconnect"))}>
                {t("settings.garmin.disconnect")}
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
      setMsg({ text: t(files.length === 1 ? "settings.import.uploaded.one" : "settings.import.uploaded.other", { n: files.length }) });
      if (fileRef.current) fileRef.current.value = "";
      reloadJobs();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  let uploadLabel = t("settings.import.upload");
  if (busy) uploadLabel = percent === null ? t("settings.import.uploading") : t("settings.import.uploadingPct", { pct: percent });

  return (
    <Card title={t("settings.import.title")}>
      <p className="muted small">{t("settings.import.intro")}</p>
      <div className="btn-row">
        <input ref={fileRef} type="file" aria-label={t("settings.import.filesAria")} accept=".fit,.zip" multiple />
        <button className="primary" disabled={busy} onClick={upload}>
          {uploadLabel}
        </button>
      </div>
      <Note message={msg} />
      <State error={jobs.error} onRetry={reloadJobs} />
      {jobs.data && jobs.data.length > 0 && (
        <div className="scroll-x">
          <table className="table small">
            <thead>
              <tr>
                <th>{t("settings.import.when")}</th>
                <th>{t("settings.import.job")}</th>
                <th>{t("settings.import.status")}</th>
                <th>{t("settings.import.detail")}</th>
              </tr>
            </thead>
            <tbody>
              {jobs.data.map((j) => (
                <tr key={j.id}>
                  <td>{fmt.dateTime(j.created_at + "Z")}</td>
                  <td>{jobKind(j.kind)}</td>
                  <td className={`status ${j.status}`}>{jobStatus(j.status)}</td>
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
      setMsg({ text: t("settings.pref.saved") });
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    }
  }

  return (
    <Card title={t("settings.pref.title")}>
      <State error={error} loading={!data && !error} onRetry={reload} />
      {values && (
        <>
          <div className="form-grid">
            {Object.entries(SETTING_LABELS).map(([k, [label, unit]]) => (
              <label key={k}>
                {t(label)} <span className="muted small">({unit()})</span>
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
              {t("settings.pref.save")}
            </button>
            {allValid ? <Note message={msg} /> : <Note message={{ text: t("settings.pref.invalid"), error: true }} />}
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
    if (data?.enabled && !window.confirm(t("settings.claude.confirmNew"))) return;
    void run(async () => setUrl((await api<{ url: string }>("/api/claude/connector", { method: "POST" })).url), t("settings.claude.copyNow")).then(reload);
  };
  const remove = () => {
    if (!window.confirm(t("settings.claude.confirmOff"))) return;
    setUrl(null);
    void run(() => api("/api/claude/connector", { method: "DELETE" }), t("settings.claude.turnedOff")).then(reload);
  };

  return (
    <Card title={t("settings.claude.title")}>
      <p className="muted small">{t("settings.claude.intro")}</p>
      <State error={error} loading={!data && !error} onRetry={reload} />
      {data && (
        <>
          <p>
            {t("settings.status")} <b>{data.enabled ? t("settings.claude.on") : t("settings.claude.off")}</b>
          </p>
          <div className="btn-row">
            <button className={data.enabled ? undefined : "primary"} disabled={busy} onClick={create}>
              {data.enabled ? t("settings.claude.newUrl") : t("settings.claude.createUrl")}
            </button>
            {data.enabled && (
              <button className="danger" disabled={busy} onClick={remove}>
                {t("settings.claude.turnOff")}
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
            <span className="muted">{t("settings.claude.private")}</span>
          </p>
          <ol className="small steps">
            <li>{t("settings.claude.step1")}</li>
            <li>{t("settings.claude.step2")}</li>
            <li>{t("settings.claude.step3")}</li>
            <li>{t("settings.claude.step4")}</li>
          </ol>
        </>
      )}
    </Card>
  );
}

export function Settings() {
  useTitle(t("settings.title"));
  const me = useMe();
  return (
    <>
      <div className="page-head">
        <h1>{t("settings.title")}</h1>
      </div>
      <PersonalApiCard />
      <ClaudeConnectorCard />
      <ImportCard />
      <GarminCard />
      <PreferencesCard />
      <AiReviewsCard />
      {me.role === "admin" && <UsersCard />}
    </>
  );
}
