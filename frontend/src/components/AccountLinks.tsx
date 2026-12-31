import { Link, NavLink } from "react-router";
import type { Me } from "../lib/me";
import { Avatar } from "./Avatar";
import { ThemeToggle } from "./ThemeToggle";

/** Theme, Settings and profile. Next to the sidebar they sit at the top right of the page; without it, in the top bar. */
export function AccountLinks({ me }: Readonly<{ me: Me }>) {
  return (
    <div className="account">
      <ThemeToggle />
      <NavLink to="/settings" className="account-settings" title="Settings" aria-label="Settings">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="3.2" />
          <path d="M10.4 3h3.2l.5 2.6 1.7 1 2.5-.9 1.6 2.8-2 1.7v2l2 1.7-1.6 2.8-2.5-.9-1.7 1-.5 2.6h-3.2l-.5-2.6-1.7-1-2.5.9-1.6-2.8 2-1.7v-2l-2-1.7 1.6-2.8 2.5.9 1.7-1Z" />
        </svg>
      </NavLink>
      <Link to="/profile" className="nav-profile" title={`Profile: ${me.email}`} aria-label="Profile">
        <Avatar user={me} size={34} />
      </Link>
    </div>
  );
}
