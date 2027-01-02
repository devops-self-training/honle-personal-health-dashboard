import { useState, type ReactNode } from "react";
import { NavLink, matchPath, useLocation } from "react-router";
import { t, type MessageKey } from "../lib/i18n";

// Labels are message keys, translated while rendering.
type Page = { to: string; label: MessageKey; icon: ReactNode };
/** `id` names the group in saved state and element ids, so it does not change with the language. */
type Group = { id: string; label: MessageKey; icon: ReactNode; pages: { to: string; label: MessageKey }[] };

const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" } as const;
const icon = (path: ReactNode) => (
  <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
    {path}
  </svg>
);

const ICONS = {
  home: icon(<path d="M12 3 2.5 11.5H5V20h5v-5.5h4V20h5v-8.5h2.5Z" fill="currentColor" />),
  calendar: icon(<path d="M4 6h16v14H4ZM4 10.5h16M8 3.5V7M16 3.5V7" {...stroke} />),
  journal: icon(<path d="M6 3.5h13v17H6ZM9.5 3.5v17M12.5 8H16M12.5 11.5H16M4 8h2M4 12h2M4 16h2" {...stroke} />),
  heart: icon(<path d="M12 21C5 15.5 2 12 2 8.2 2 5.3 4.3 3 7.1 3 9 3 10.9 4 12 5.7 13.1 4 15 3 16.9 3 19.7 3 22 5.3 22 8.2 22 12 19 15.5 12 21Z" fill="currentColor" />),
  stopwatch: icon(<path d="M12 21a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15ZM12 6V3M9.5 3h5M12 13.5l3 2.5M18 6.5l1.5 1.5" {...stroke} />),
};

const DAILY: Page[] = [
  { to: "/", label: "dashboard.nav.dashboard", icon: ICONS.home },
  { to: "/calendar", label: "dashboard.nav.calendar", icon: ICONS.calendar },
  { to: "/journal", label: "dashboard.nav.journal", icon: ICONS.journal },
];
const GROUPS: Group[] = [
  {
    id: "Health",
    label: "dashboard.nav.health",
    icon: ICONS.heart,
    pages: [
      { to: "/health", label: "dashboard.nav.dailyHealth" },
      { to: "/sleep", label: "dashboard.nav.sleep" },
      { to: "/body", label: "dashboard.nav.body" },
    ],
  },
  {
    id: "Fitness",
    label: "dashboard.nav.fitness",
    icon: ICONS.stopwatch,
    pages: [
      { to: "/activities", label: "dashboard.nav.activities" },
      { to: "/training", label: "dashboard.nav.training" },
    ],
  },
];

const isAt = (to: string, pathname: string) => !!matchPath({ path: to, end: to === "/" }, pathname);

/** The menu name of the page at this address, for the phone's top bar. */
export function pageName(pathname: string): string | undefined {
  const page = [...DAILY, ...GROUPS.flatMap((g) => g.pages)].find((p) => isAt(p.to, pathname));
  return page && t(page.label);
}

const KEY = "nav-closed";

function readClosed(): string[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function PageLinks({ pages }: Readonly<{ pages: Page[] }>) {
  return (
    <ul className="nav-section">
      {pages.map((p) => (
        <li key={p.to}>
          <NavLink to={p.to} end={p.to === "/"} className="nav-item">
            {p.icon}
            {t(p.label)}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

/** Every page but Settings and Profile (see AccountLinks), grouped by topic. Groups start open; the ones the user closes stay closed on this device. */
export function NavLinks({ id }: Readonly<{ id: string }>) {
  const { pathname } = useLocation();
  const [closed, setClosed] = useState(readClosed);

  function toggle(label: string) {
    const next = closed.includes(label) ? closed.filter((l) => l !== label) : [...closed, label];
    setClosed(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* storage blocked: the choice lasts until the page reloads */
    }
  }

  return (
    <div id={id} className="nav-links">
      <PageLinks pages={DAILY} />
      <ul className="nav-section topics">
        {GROUPS.map((g) => {
          const open = !closed.includes(g.id);
          const holdsPage = g.pages.some((p) => isAt(p.to, pathname));
          const listId = `nav-${g.id.toLowerCase()}`;
          return (
            <li key={g.id}>
              <button className={`nav-item${!open && holdsPage ? " active" : ""}`} aria-expanded={open} aria-controls={listId} onClick={() => toggle(g.id)}>
                {g.icon}
                {t(g.label)}
                <svg className="nav-chevron" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
                  <path d="m2 4 4 4 4-4" {...stroke} />
                </svg>
              </button>
              <ul id={listId} hidden={!open}>
                {g.pages.map((p) => (
                  <li key={p.to}>
                    <NavLink to={p.to} className="nav-item nav-sub">
                      {t(p.label)}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
