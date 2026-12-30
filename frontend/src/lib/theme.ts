import { useEffect, useState } from "react";

export type ThemePref = "system" | "light" | "dark";

const KEY = "theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";
/** The browser bar colour for each theme: the top of the page background. */
const BAR: Record<"light" | "dark", string> = { light: "#eef3f8", dark: "#0e1628" };

export function themePref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

/** Puts the theme on <html data-theme>, which the CSS and useDark() follow. public/theme.js does the same before the page draws. */
function applyTheme(pref: ThemePref) {
  const dark = pref === "dark" || (pref === "system" && window.matchMedia(DARK_QUERY).matches);
  const theme = dark ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", BAR[theme]);
}

export function setThemePref(pref: ThemePref) {
  try {
    if (pref === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, pref);
  } catch {
    /* storage blocked: the choice lasts until the page reloads */
  }
  applyTheme(pref);
  window.dispatchEvent(new Event("themepref"));
}

/** The saved choice, and a setter. While it is "system", the page follows the system setting as it changes. */
export function useThemePref(): [ThemePref, (p: ThemePref) => void] {
  const [pref, setPref] = useState(themePref);
  useEffect(() => {
    const onPref = () => setPref(themePref());
    const mq = window.matchMedia(DARK_QUERY);
    const onSystem = () => themePref() === "system" && applyTheme("system");
    window.addEventListener("themepref", onPref);
    mq.addEventListener("change", onSystem);
    applyTheme(themePref());
    return () => {
      window.removeEventListener("themepref", onPref);
      mq.removeEventListener("change", onSystem);
    };
  }, []);
  return [pref, setThemePref];
}

/** True while the page shows the dark theme, whether chosen or from the system. */
export function useDark(): boolean {
  const read = () => document.documentElement.dataset.theme === "dark";
  const [dark, setDark] = useState(read);
  useEffect(() => {
    const mo = new MutationObserver(() => setDark(read()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);
  return dark;
}

/** `sleep` is deep, light, REM, awake: each at least 3:1 on a card, and neighbours stay distinct with colour blindness. */
export function chartColors(dark: boolean) {
  return dark
    ? { text: "#c9d1de", muted: "#8592a6", grid: "#223049", bg: "transparent", series: ["#4aa8ff", "#ff8a4c", "#4cd4a0", "#c084fc", "#f5c542"], sleep: ["#4f74e8", "#a9d6ff", "#b56cf5", "#ffb067"] }
    : { text: "#1f2328", muted: "#656d76", grid: "#e6e8eb", bg: "transparent", series: ["#0969da", "#d4580f", "#1a7f5a", "#8250df", "#b08800"], sleep: ["#1e3a8a", "#2f7de1", "#86198f", "#c2570c"] };
}
