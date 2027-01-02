import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { t } from "../lib/i18n";
import type { Me } from "../lib/me";
import { AccountLinks } from "./AccountLinks";
import { NavLinks, pageName } from "./NavLinks";

/** Pages that are not in the menu but have a link next to it. */
const OTHER_PAGES = { "/profile": "nav.profile", "/settings": "nav.settings" } as const;

/**
 * The page menu. Wide screens show it as a sidebar.
 * On smaller ones it shrinks to a top bar with the current page and a menu button that opens the same list.
 */
export function Nav({ me, onLogout }: Readonly<{ me: Me; onLogout: () => void }>) {
  const [open, setOpen] = useState(false);
  const nav = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();
  const current = pageName(pathname) ?? (pathname in OTHER_PAGES ? t(OTHER_PAGES[pathname as keyof typeof OTHER_PAGES]) : t("nav.menu"));

  // A link was followed: close the menu.
  useEffect(() => setOpen(false), [pathname]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      setOpen(false);
      toggle.current?.focus();
    }
    function onPointer(e: PointerEvent) {
      if (!nav.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <nav ref={nav} className={`nav${open ? " open" : ""}`} aria-label={t("nav.pages")}>
      <button ref={toggle} className="nav-toggle" aria-expanded={open} aria-controls="nav-menu" onClick={() => setOpen((o) => !o)}>
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <path d={open ? "M4 4l10 10M14 4L4 14" : "M2 5h14M2 9h14M2 13h14"} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" fill="none" />
        </svg>
        <span>{current}</span>
        <span className="sr-only">{open ? t("nav.close") : t("nav.open")}</span>
      </button>
      <NavLinks id="nav-menu" />
      <AccountLinks me={me} />
      <div className="nav-foot">
        <button className="link logout" onClick={onLogout} title={t("nav.signedInAs", { email: me.email })}>
          {t("nav.signOut")}
        </button>
      </div>
    </nav>
  );
}
