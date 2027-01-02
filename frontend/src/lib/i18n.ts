import { en } from "../locales/en";
import { vi } from "../locales/vi";

export type Lang = "en" | "vi";
export type MessageKey = keyof typeof en;

const KEY = "lang";
const DICTS: Record<Lang, Record<MessageKey, string>> = { en, vi };

function readLang(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "en" || saved === "vi") return saved;
  } catch {
    /* storage blocked: fall back to the browser language */
  }
  return navigator.language.toLowerCase().startsWith("vi") ? "vi" : "en";
}

let current: Lang = readLang();
document.documentElement.lang = current;

export function lang(): Lang {
  return current;
}

/**
 * The locale for dates and numbers. English keeps the browser's own locale (so en-GB still gets
 * day-month order), unless the browser is Vietnamese and the user picked English.
 */
export function locale(): string | undefined {
  if (current === "vi") return "vi-VN";
  return navigator.language.toLowerCase().startsWith("vi") ? "en" : undefined;
}

/**
 * Saves the choice and tells the app root to remount, so every t() call runs again and pages
 * reload their data, which the server now writes in the new language.
 */
export function setLang(next: Lang) {
  try {
    localStorage.setItem(KEY, next);
  } catch {
    /* storage blocked: the choice lasts until the page reloads */
  }
  current = next;
  document.documentElement.lang = next;
  window.dispatchEvent(new Event("langpref"));
}

/**
 * The text for a key in the current language, with {name} placeholders filled in.
 * Call it while rendering, never at module level: a module-level constant keeps the language
 * it had when the module loaded.
 */
export function t(key: MessageKey, vars?: Record<string, string | number>): string {
  let text = DICTS[current][key] ?? en[key];
  if (vars) for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(String(v));
  return text;
}
