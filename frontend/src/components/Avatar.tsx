import { useState } from "react";
import type { Me } from "../lib/me";

/** The profile picture from sign-in, or the first letter of the name or email. */
export function Avatar({ user, size = 32 }: { user: Pick<Me, "email" | "name" | "avatar">; size?: number }) {
  const [broken, setBroken] = useState(false);
  const letter = (user.name || user.email).trim().charAt(0).toUpperCase();
  const style = { width: size, height: size, fontSize: size * 0.45 };
  if (user.avatar && !broken) {
    return <img className="avatar" src={user.avatar} alt="" width={size} height={size} style={style} onError={() => setBroken(true)} />;
  }
  return (
    <span className="avatar avatar-letter" style={style} aria-hidden="true">
      {letter}
    </span>
  );
}
