import { createContext, useContext } from "react";

export type Me = { id: number; email: string; name: string | null; role: "admin" | "member"; ai_reviews_enabled: boolean; avatar: string | null };

export const MeContext = createContext<Me | null>(null);

/** The signed-in user. Pages only render after sign-in, so there always is one. */
export function useMe(): Me {
  const me = useContext(MeContext);
  if (!me) throw new Error("useMe needs a signed-in user");
  return me;
}
