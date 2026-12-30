import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";
import { State } from "./components/Card";
import { Nav } from "./components/Nav";
import { ApiError, api } from "./lib/api";
import { MeContext, type Me } from "./lib/me";
import { Login } from "./pages/Login";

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

// Pages pull in ECharts and MapLibre; load each one only when opened, so the login screen stays small.
const Dashboard = lazy(() => loadPage(() => import("./pages/Dashboard")).then((m) => ({ default: m.Dashboard })));
const Activities = lazy(() => loadPage(() => import("./pages/Activities")).then((m) => ({ default: m.Activities })));
const ActivityDetail = lazy(() => loadPage(() => import("./pages/ActivityDetail")).then((m) => ({ default: m.ActivityDetail })));
const Training = lazy(() => loadPage(() => import("./pages/Training")).then((m) => ({ default: m.Training })));
const Journal = lazy(() => loadPage(() => import("./pages/Journal")).then((m) => ({ default: m.Journal })));
const Health = lazy(() => loadPage(() => import("./pages/Health")).then((m) => ({ default: m.Health })));
const Sleep = lazy(() => loadPage(() => import("./pages/Sleep")).then((m) => ({ default: m.Sleep })));
const Body = lazy(() => loadPage(() => import("./pages/Body")).then((m) => ({ default: m.Body })));
const Calendar = lazy(() => loadPage(() => import("./pages/Calendar")).then((m) => ({ default: m.Calendar })));
const Profile = lazy(() => loadPage(() => import("./pages/Profile")).then((m) => ({ default: m.Profile })));
const Landing = lazy(() => loadPage(() => import("./pages/Landing")).then((m) => ({ default: m.Landing })));
const Settings = lazy(() => loadPage(() => import("./pages/Settings")).then((m) => ({ default: m.Settings })));

const NAV = [
  ["/", "Dashboard"],
  ["/activities", "Activities"],
  ["/calendar", "Calendar"],
  ["/training", "Training"],
  ["/journal", "Journal"],
  ["/health", "Health"],
  ["/sleep", "Sleep"],
  ["/body", "Body"],
  ["/settings", "Settings"],
] as const;

export function App() {
  const [auth, setAuth] = useState<"checking" | "in" | "out" | "failed">("checking");
  const [me, setMe] = useState<Me | null>(null);
  const [problem, setProblem] = useState("");
  const { pathname, search } = useLocation();

  const check = useCallback(() => {
    setAuth("checking");
    api<Me>("/api/auth/me")
      .then((user) => {
        setMe(user);
        setAuth("in");
      })
      .catch((e: Error) => {
        // Only a 401 means signed out. Anything else is a server or network problem.
        if (e instanceof ApiError && e.status === 401) return setAuth("out");
        setProblem(e.message);
        setAuth("failed");
      });
  }, []);

  useEffect(() => {
    check();
    const out = () => setAuth("out");
    window.addEventListener("auth:logout", out);
    return () => window.removeEventListener("auth:logout", out);
  }, [check]);

  if (auth === "checking") {
    return (
      <main className="content">
        <State loading cards={4} />
      </main>
    );
  }
  if (auth === "failed") {
    return (
      <main className="login">
        <div className="card login-card" role="alert">
          <h1>Dashboard unavailable</h1>
          <p className="state">{problem}</p>
          <button className="primary" onClick={check}>
            Try again
          </button>
        </div>
      </main>
    );
  }
  if (auth === "out" || !me) {
    // Signed-out visitors to the home page get the landing page. Every other address, and a failed
    // single sign-on (which comes back to /?login_error=…), shows the sign-in form.
    if (pathname === "/" && !search.includes("login_error")) {
      return (
        <Suspense fallback={null}>
          <Landing />
        </Suspense>
      );
    }
    return <Login onLogin={check} />;
  }

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    setAuth("out");
  }

  return (
    <MeContext.Provider value={me}>
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <Nav items={NAV} me={me} onLogout={logout} />
      <main className="content" id="main" tabIndex={-1}>
        <Suspense fallback={<State loading cards={4} />}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/activities" element={<Activities />} />
          <Route path="/activities/:id" element={<ActivityDetail />} />
          <Route path="/training" element={<Training />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/health" element={<Health />} />
          <Route path="/sleep" element={<Sleep />} />
          <Route path="/body" element={<Body />} />
          <Route path="/calendar" element={<Calendar />} />
          {/* Old bookmarks. */}
          <Route path="/heatmaps" element={<Navigate to="/calendar" replace />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
        </Suspense>
      </main>
    </div>
    </MeContext.Provider>
  );
}
