import { useApi } from "./useApi";

export type AiStatus = { enabled: boolean; model: string | null };

/** Whether Workers AI reviews are configured on the server, and which model they use. */
export function useAi(): AiStatus {
  const { data } = useApi<AiStatus>("/api/claude/ai");
  return data ?? { enabled: false, model: null };
}
