import { useEffect, useState } from "react";

export function useDark(): boolean {
  const query = "(prefers-color-scheme: dark)";
  const [dark, setDark] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = (e: MediaQueryListEvent) => setDark(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return dark;
}

/** `sleep` is deep, light, REM, awake: each at least 3:1 on a card, and neighbours stay distinct with colour blindness. */
export function chartColors(dark: boolean) {
  return dark
    ? { text: "#c9ced6", muted: "#7d8590", grid: "#262b33", bg: "transparent", series: ["#4aa8ff", "#ff8a4c", "#4cd4a0", "#c084fc", "#f5c542"], heat: ["#16202c", "#0e4a7a", "#1f7fd1", "#62b6ff", "#d6ecff"], sleep: ["#4f74e8", "#a9d6ff", "#b56cf5", "#ffb067"] }
    : { text: "#1f2328", muted: "#656d76", grid: "#e6e8eb", bg: "transparent", series: ["#0969da", "#d4580f", "#1a7f5a", "#8250df", "#b08800"], heat: ["#eef3f8", "#b6d4f2", "#5ea4e6", "#1f6fc0", "#0b3d73"], sleep: ["#1e3a8a", "#2f7de1", "#86198f", "#c2570c"] };
}
