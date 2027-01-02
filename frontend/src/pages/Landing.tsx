import "@fontsource-variable/bricolage-grotesque/opsz.css";
import "./landing.css";
import { useState } from "react";
import { Link } from "react-router";
import { LangToggle } from "../components/LangToggle";
import { ThemeToggle } from "../components/ThemeToggle";
import { t, type MessageKey } from "../lib/i18n";
import { useTitle } from "../lib/useTitle";
import { DayArt, Readout } from "./landing/DayArt";
import { Glyph } from "./landing/Glyphs";

const REPO = "https://github.com/devops-self-training/honle-personal-health-dashboard";

/** The person behind the project. Edit freely: this is the only place it lives. The text is in the landing locale files. */
const ABOUT = {
  name: "Howard D. Le",
  initials: "HL",
  github: "https://github.com/akakshuki",
  handle: "akakshuki",
  text: ["landing.about.text1", "landing.about.text2"] as MessageKey[],
};

type PageId = "dashboard" | "daily" | "calendar" | "journal" | "activities" | "training" | "sleep" | "body";

/** The app's pages, grouped by what part of life they cover. Names and text come from `landing.group.*` and `landing.page.*`. */
const GROUPS: { id: "everyDay" | "moving" | "resting"; pages: PageId[] }[] = [
  { id: "everyDay", pages: ["dashboard", "daily", "calendar", "journal"] },
  { id: "moving", pages: ["activities", "training"] },
  { id: "resting", pages: ["sleep", "body"] },
];

const SOURCES: { id: "garmin" | "huawei"; name: string; status: "now" | "planned" }[] = [
  { id: "garmin", name: "Garmin", status: "now" },
  { id: "huawei", name: "Huawei", status: "planned" },
];

const PRIVACY: MessageKey[] = [
  "landing.privacy.server",
  "landing.privacy.isolation",
  "landing.privacy.encrypted",
  "landing.privacy.signIn",
  "landing.privacy.backups",
  "landing.privacy.delete",
];

/** What signed-out visitors see first. */
export function Landing() {
  useTitle(t("landing.title"));
  // The run: the most telling moment of the illustrative day.
  const [at, setAt] = useState(18.4);

  return (
    <div className="landing">
      <header className="lp-bar">
        <span className="lp-mark">Honle Health</span>
        <nav aria-label={t("landing.nav.site")}>
          <a href="#pages">{t("landing.nav.pages")}</a>
          <a href="#run">{t("landing.nav.selfHost")}</a>
          <a href="#about">{t("landing.nav.about")}</a>
          <LangToggle />
          <ThemeToggle />
          <Link className="lp-button" to="/login">
            {t("landing.signIn")}
          </Link>
        </nav>
      </header>

      <section className="lp-hero">
        <div className="lp-wrap lp-hero-grid">
          <div>
            <h1>{t("landing.hero.title")}</h1>
            <p className="lp-lead">{t("landing.hero.lead")}</p>
            <div className="lp-actions">
              <Link className="lp-button lp-primary" to="/login">
                {t("landing.signIn")}
              </Link>
              <a className="lp-button" href="#run">
                {t("landing.hero.hostOwn")}
              </a>
            </div>
          </div>
          <Readout at={at} />
        </div>
        <div className="lp-wrap">
          <DayArt at={at} onAt={setAt} />
        </div>
      </section>

      <main className="lp-body">
        <section className="lp-wrap lp-section" id="pages" aria-labelledby="pages-title">
          <h2 id="pages-title">{t("landing.pages.title")}</h2>
          <div className="lp-groups">
            {GROUPS.map((g) => (
              <section key={g.id} className="lp-group" aria-label={t(`landing.group.${g.id}.name`)}>
                <div className="lp-group-head">
                  <h3>{t(`landing.group.${g.id}.name`)}</h3>
                  <p>{t(`landing.group.${g.id}.text`)}</p>
                </div>
                <ul className="lp-pages">
                  {g.pages.map((pg) => (
                    <li key={pg}>
                      <Glyph page={pg} />
                      <div>
                        <h4>{t(`landing.page.${pg}.name`)}</h4>
                        <p>{t(`landing.page.${pg}.text`)}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
          <p className="lp-extra">{t("landing.pages.extra")}</p>
        </section>

        <section className="lp-wrap lp-section" aria-labelledby="sources">
          <h2 id="sources">{t("landing.sources.title")}</h2>
          <ul className="lp-sources">
            {SOURCES.map((s) => (
              <li key={s.id}>
                <h3>{s.name}</h3>
                <span className={`lp-status ${s.status}`}>{s.status === "now" ? t("landing.sources.now") : t("landing.sources.planned")}</span>
                <p>{t(`landing.sources.${s.id}`)}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="lp-wrap lp-section lp-split" aria-labelledby="private">
          <h2 id="private">{t("landing.privacy.title")}</h2>
          <ul className="lp-privacy">
            {PRIVACY.map((p) => (
              <li key={p}>{t(p)}</li>
            ))}
          </ul>
        </section>

        <section className="lp-wrap lp-section lp-split" id="run" aria-labelledby="run-title">
          <div>
            <h2 id="run-title">{t("landing.run.title")}</h2>
            <p className="lp-note">
              {t("landing.run.noteBefore")}
              <a href={`${REPO}#deploy`}>{t("landing.run.noteLink")}</a>
              {t("landing.run.noteAfter")}
            </p>
          </div>
          <ol className="lp-steps">
            <li>
              <p>{t("landing.run.step1")}</p>
              <pre>
                <code>cp .env.example .env</code>
              </pre>
            </li>
            <li>
              <p>{t("landing.run.step2")}</p>
              <pre>
                <code>docker compose run --rm --no-deps api python -m app.genkeys</code>
              </pre>
            </li>
            <li>
              <p>{t("landing.run.step3")}</p>
              <pre>
                <code>docker compose up -d --build</code>
              </pre>
            </li>
          </ol>
        </section>

        <section className="lp-wrap lp-section" id="about" aria-labelledby="about-title">
          <div className="lp-about">
            <span className="lp-monogram" aria-hidden="true">
              {ABOUT.initials}
            </span>
            <div>
              <h2 id="about-title">{t("landing.about.title")}</h2>
              <p className="lp-about-name">{ABOUT.name}</p>
              {ABOUT.text.map((key) => (
                <p key={key}>{t(key)}</p>
              ))}
              <p className="lp-about-links">
                <a href={ABOUT.github}>{t("landing.about.github", { handle: ABOUT.handle })}</a>
                <a href={REPO}>{t("landing.about.source")}</a>
              </p>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-wrap lp-foot">
        <p>{t("landing.foot.disclaimer")}</p>
        <Link to="/login">{t("landing.signIn")}</Link>
      </footer>
    </div>
  );
}
