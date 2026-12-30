import "@fontsource-variable/bricolage-grotesque/opsz.css";
import "./landing.css";
import { useState } from "react";
import { Link } from "react-router";
import { ThemeToggle } from "../components/ThemeToggle";
import { useTitle } from "../lib/useTitle";
import { DayArt, Readout } from "./landing/DayArt";
import { Glyph } from "./landing/Glyphs";

const REPO = "https://github.com/devops-self-training/honle-personal-health-dashboard";

/** The person behind the project. Edit freely: this is the only place it lives. */
const ABOUT = {
  name: "Howard D. Le",
  initials: "HL",
  github: "https://github.com/akakshuki",
  handle: "akakshuki",
  text: [
    "I built Honle Health because I wanted my watch's data somewhere I could look at it my way, and keep it.",
    "It runs on my home Kubernetes cluster, deployed by Argo CD, and I use it every morning. It is open source, so you can run your own, or send an issue or idea on GitHub.",
  ],
};

/** The app's pages, grouped by what part of life they cover. */
const GROUPS: { name: string; text: string; pages: { name: string; text: string }[] }[] = [
  {
    name: "Every day",
    text: "What today looks like, and how the days add up.",
    pages: [
      { name: "Dashboard", text: "Today at a glance: steps, sleep, stress, Body Battery, resting heart rate, HRV and your latest activities." },
      { name: "Daily health", text: "Steps, calories, intensity minutes, stress, Body Battery and resting heart rate, day by day." },
      { name: "Calendar", text: "A month of activities, distance, sleep and steps, and the habits you kept." },
      { name: "Journal", text: "Tag a day and add a note, then see how the night after went." },
    ],
  },
  {
    name: "Moving",
    text: "Each workout, and how hard you have been training.",
    pages: [
      { name: "Activities", text: "Every run, ride and walk, with pace, heart-rate zones, splits and the route on a map." },
      { name: "Training", text: "Training load against your usual week, personal records and dated goals." },
    ],
  },
  {
    name: "Resting and body",
    text: "How you sleep, and how your body changes over months.",
    pages: [
      { name: "Sleep", text: "Each night in detail, with stages, heart rate, trends and recommendations." },
      { name: "Body and HRV", text: "Weight, body fat, VO₂ max, fitness age and nightly HRV." },
    ],
  },
];

const SOURCES: { name: string; status: "now" | "planned"; text: string }[] = [
  {
    name: "Garmin",
    status: "now",
    text: "Sync with a Garmin Personal API key, upload .fit files or a full Garmin export, or receive pushes from the Garmin Health API.",
  },
  { name: "Huawei", status: "planned", text: "Import from Huawei Health is planned. It does not work yet." },
];

const PRIVACY = [
  "It runs on your server, with Docker Compose or Kubernetes. Nothing goes to a vendor's cloud.",
  "Each person sees only their own data. An admin cannot read anyone else's.",
  "Device keys are encrypted at rest.",
  "Sign in with single sign-on, such as GitHub or Google through Dex, or with a password.",
  "Nightly backups, with an optional encrypted copy off-site.",
  "Anyone can delete their account, and their data goes with it.",
];

/** What signed-out visitors see first. */
export function Landing() {
  useTitle("Your health data, on your own server");
  // The run: the most telling moment of the illustrative day.
  const [at, setAt] = useState(18.4);

  return (
    <div className="landing">
      <header className="lp-bar">
        <span className="lp-mark">Honle Health</span>
        <nav aria-label="Site">
          <a href="#pages">Pages</a>
          <a href="#run">Self-host</a>
          <a href="#about">About</a>
          <ThemeToggle />
          <Link className="lp-button" to="/login">
            Sign in
          </Link>
        </nav>
      </header>

      <section className="lp-hero">
        <div className="lp-wrap lp-hero-grid">
          <div>
            <h1>Everything your watch measures, on a server you own.</h1>
            <p className="lp-lead">
              Activity, heart rate, HRV, stress, sleep, training and your own notes, in one dashboard you host yourself, for you and the people you invite.
              Works with Garmin today; Huawei is next.
            </p>
            <div className="lp-actions">
              <Link className="lp-button lp-primary" to="/login">
                Sign in
              </Link>
              <a className="lp-button" href="#run">
                Host your own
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
          <h2 id="pages-title">Eight pages, one place</h2>
          <div className="lp-groups">
            {GROUPS.map((g) => (
              <section key={g.name} className="lp-group" aria-label={g.name}>
                <div className="lp-group-head">
                  <h3>{g.name}</h3>
                  <p>{g.text}</p>
                </div>
                <ul className="lp-pages">
                  {g.pages.map((pg) => (
                    <li key={pg.name}>
                      <Glyph page={pg.name} />
                      <div>
                        <h4>{pg.name}</h4>
                        <p>{pg.text}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
          <p className="lp-extra">Optional: written reviews through Cloudflare Workers AI, or ask Claude about your data through your own connector.</p>
        </section>

        <section className="lp-wrap lp-section" aria-labelledby="sources">
          <h2 id="sources">Where the data comes from</h2>
          <ul className="lp-sources">
            {SOURCES.map((s) => (
              <li key={s.name}>
                <h3>{s.name}</h3>
                <span className={`lp-status ${s.status}`}>{s.status === "now" ? "Works now" : "Planned"}</span>
                <p>{s.text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="lp-wrap lp-section lp-split" aria-labelledby="private">
          <h2 id="private">Yours, not a vendor's</h2>
          <ul className="lp-privacy">
            {PRIVACY.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </section>

        <section className="lp-wrap lp-section lp-split" id="run" aria-labelledby="run-title">
          <div>
            <h2 id="run-title">Run it yourself</h2>
            <p className="lp-note">
              You need a server with Docker and a domain. The <a href={`${REPO}#deploy`}>full guide</a> covers single sign-on, users and Kubernetes.
            </p>
          </div>
          <ol className="lp-steps">
            <li>
              <p>Copy the settings file and fill it in.</p>
              <pre>
                <code>cp .env.example .env</code>
              </pre>
            </li>
            <li>
              <p>Generate the secrets and paste them into it.</p>
              <pre>
                <code>docker compose run --rm --no-deps api python -m app.genkeys</code>
              </pre>
            </li>
            <li>
              <p>Start it, then open your domain.</p>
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
              <h2 id="about-title">About me</h2>
              <p className="lp-about-name">{ABOUT.name}</p>
              {ABOUT.text.map((t) => (
                <p key={t}>{t}</p>
              ))}
              <p className="lp-about-links">
                <a href={ABOUT.github}>@{ABOUT.handle} on GitHub</a>
                <a href={REPO}>The source code</a>
              </p>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-wrap lp-foot">
        <p>Honle Health shows patterns in your data. It is not medical advice.</p>
        <Link to="/login">Sign in</Link>
      </footer>
    </div>
  );
}
