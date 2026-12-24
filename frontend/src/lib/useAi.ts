import { useApi } from "./useApi";

/** `available`: set up on the server. `enabled`: also turned on by this user. */
export type AiStatus = { available: boolean; enabled: boolean; model: string | null };

/** Whether this user can ask for Workers AI reviews, and which model they use. */
export function useAi(): AiStatus {
  const { data } = useApi<AiStatus>("/api/claude/ai");
  return data ?? { available: false, enabled: false, model: null };
}
