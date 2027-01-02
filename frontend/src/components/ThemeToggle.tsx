import { t } from "../lib/i18n";
import { useThemePref, type ThemePref } from "../lib/theme";

const ORDER: ThemePref[] = ["system", "light", "dark"];
const name = (p: ThemePref) => t(`theme.${p}`);

/** Sun, moon, or a half-filled circle for "as the system". */
function Icon({ pref }: Readonly<{ pref: ThemePref }>) {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round" as const };
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
      {pref === "light" && (
        <>
          <circle cx="9" cy="9" r="3.4" {...common} />
          <path d="M9 1.5v1.8M9 14.7v1.8M1.5 9h1.8M14.7 9h1.8M3.7 3.7l1.3 1.3M13 13l1.3 1.3M3.7 14.3L5 13M13 5l1.3-1.3" {...common} />
        </>
      )}
      {pref === "dark" && <path d="M14.8 11.2A6.3 6.3 0 0 1 6.8 3.2a6.3 6.3 0 1 0 8 8z" {...common} />}
      {pref === "system" && (
        <>
          <circle cx="9" cy="9" r="6.3" {...common} />
          <path d="M9 2.7a6.3 6.3 0 0 1 0 12.6z" fill="currentColor" />
        </>
      )}
    </svg>
  );
}

/** One button that steps through System, Light and Dark. */
export function ThemeToggle() {
  const [pref, setPref] = useThemePref();
  const next = ORDER[(ORDER.indexOf(pref) + 1) % ORDER.length];
  return (
    <button className="theme-toggle" onClick={() => setPref(next)} aria-label={t("theme.aria", { name: name(pref), next: name(next).toLowerCase() })} title={t("theme.label", { name: name(pref) })}>
      <Icon pref={pref} />
    </button>
  );
}
