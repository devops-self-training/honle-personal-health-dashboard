import { lang, t } from "./i18n";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  // The server writes insight and error text in this language.
  // The offset (minutes east of UTC) tells it which day is today here. Read each time: it changes with travel and daylight saving.
  const headers: Record<string, string> = { "Accept-Language": lang(), "X-UTC-Offset": String(-new Date().getTimezoneOffset()) };
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(path, { credentials: "same-origin", ...init, headers: { ...headers, ...init.headers } });
  } catch {
    // Status 0: no answer at all.
    throw new ApiError(0, t("api.unreachable"));
  }
  if (res.status === 401 && !path.startsWith("/api/auth")) {
    window.dispatchEvent(new Event("auth:logout"));
  }
  if (!res.ok) {
    let detail = res.status >= 500 ? t("api.serverError", { status: res.status }) : res.statusText;
    try {
      const sent = (await res.json()).detail;
      // Validation errors come as a list. A 500 says nothing useful, so keep the text above.
      if (Array.isArray(sent)) detail = sent.map((d) => d.msg ?? t("api.invalidValue")).join(". ");
      else if (sent && res.status !== 500) detail = sent;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, String(detail));
  }
  return res.json() as Promise<T>;
}

export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
