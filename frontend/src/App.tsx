import { Suspense, lazy, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./lib/api";
import { Activities } from "./pages/Activities";
import { Body } from "./pages/Body";
import { Dashboard } from "./pages/Dashboard";
import { Health } from "./pages/Health";
import { Login } from "./pages/Login";
import { Settings } from "./pages/Settings";
import { Sleep } from "./pages/Sleep";

/**
 * Load a page chunk. After a rebuild, an open tab may ask for a chunk that no longer
 * exists; reload once to pick up the new build instead of showing a blank page.
 */
function loadPage<T>(load: () => Promise<T>): Promise<T> {
  return load().then(
    (mod) => {
      try {
        sessionStorage.removeItem("chunk-reload");
      } catch {
        /* ignore */
      }
      return mod;
    },
    (err) => {
    let reloaded = false;
    try {
      reloaded = sessionStorage.getItem("chunk-reload") === "1";
      sessionStorage.setItem("chunk-reload", "1");
    } catch {
      /* storage blocked: reload anyway, at most once per page load */
    }
    if (!reloaded) window.location.reload();
    throw err;
    },
  );
}

// Map pages pull in MapLibre and deck.gl; load them only when opened.
const ActivityDetail = lazy(() => loadPage(() => import("./pages/ActivityDetail")).then((m) => ({ default: m.ActivityDetail })));
const Heatmaps = lazy(() => loadPage(() => import("./pages/Heatmaps")).then((m) => ({ default: m.Heatmaps })));

const NAV = [
  ["/", "Dashboard"],
  ["/activities", "Activities"],
  ["/health", "Health"],
  ["/sleep", "Sleep"],
  ["/body", "Body"],
  ["/heatmaps", "Heatmaps"],
  ["/settings", "Settings"],
] as const;

export function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);

  useEffect(() => {
    api("/api/auth/me")
      .then(() => setAuthed(true))
      .catch(() => setAuthed(false));
    const out = () => setAuthed(false);
    window.addEventListener("auth:logout", out);
    return () => window.removeEventListener("auth:logout", out);
  }, []);

  if (authed === null) return null;
  if (!authed) return <Login onLogin={() => setAuthed(true)} />;

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    setAuthed(false);
  }

  return (
    <div className="shell">
      <nav className="nav">
        <span className="brand">Garmin</span>
        <div className="nav-links">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </div>
        <button className="link logout" onClick={logout}>
          Sign out
        </button>
      </nav>
      <main className="content">
        <Suspense fallback={<p className="state">Loading…</p>}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/activities" element={<Activities />} />
          <Route path="/activities/:id" element={<ActivityDetail />} />
          <Route path="/health" element={<Health />} />
          <Route path="/sleep" element={<Sleep />} />
          <Route path="/body" element={<Body />} />
          <Route path="/heatmaps" element={<Heatmaps />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
        </Suspense>
      </main>
    </div>
  );
}
