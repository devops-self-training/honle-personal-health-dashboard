import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App } from "./App";
import { lang } from "./lib/i18n";
import "./styles.css";

/** Remounts the app when the language changes, so all text is rendered again and pages reload their data. */
function LangRoot() {
  const [current, setCurrent] = useState(lang);
  useEffect(() => {
    const onLang = () => setCurrent(lang());
    window.addEventListener("langpref", onLang);
    return () => window.removeEventListener("langpref", onLang);
  }, []);
  return <App key={current} />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <LangRoot />
    </BrowserRouter>
  </React.StrictMode>,
);
