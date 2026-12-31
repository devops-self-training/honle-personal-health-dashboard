import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import type { Me } from "../lib/me";
import { Avatar } from "./Avatar";
import { NavLinks, pageName } from "./NavLinks";
import { ThemeToggle } from "./ThemeToggle";

/**
 * The page menu. Wide screens show it as a sidebar.
 * On smaller ones it shrinks to a top bar with the current page and a menu button that opens the same list.
 */
export function Nav({ me, onLogout }: Readonly<{ me: Me; onLogout: () => void }>) {
  const [open, setOpen] = useState(false);
  const nav = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();
  const current = pageName(pathname) ?? (pathname === "/profile" ? "Profile" : "Menu");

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
    <nav ref={nav} className={`nav${open ? " open" : ""}`} aria-label="Pages">
      <button ref={toggle} className="nav-toggle" aria-expanded={open} aria-controls="nav-menu" onClick={() => setOpen((o) => !o)}>
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
          <path d={open ? "M4 4l10 10M14 4L4 14" : "M2 5h14M2 9h14M2 13h14"} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" fill="none" />
        </svg>
        <span>{current}</span>
        <span className="sr-only">, {open ? "close" : "open"} the page menu</span>
      </button>
      <NavLinks id="nav-menu" />
      <div className="nav-foot">
        <ThemeToggle />
        <Link to="/profile" className="nav-profile" title={`Profile: ${me.email}`} aria-label="Profile">
          <Avatar user={me} size={30} />
        </Link>
        <button className="link logout" onClick={onLogout} title={`Signed in as ${me.email}`}>
          Sign out
        </button>
      </div>
    </nav>
  );
}
