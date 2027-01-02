import { lang, setLang, t } from "../lib/i18n";

/** One button that switches between English and Vietnamese. It shows the current language's code. */
export function LangToggle() {
  const current = lang();
  return (
    <button
      className="theme-toggle lang-toggle"
      onClick={() => setLang(current === "vi" ? "en" : "vi")}
      aria-label={`${t("lang.label")}: ${current.toUpperCase()}. ${t("lang.switchTo")}`}
      title={t("lang.switchTo")}
    >
      {current.toUpperCase()}
    </button>
  );
}
