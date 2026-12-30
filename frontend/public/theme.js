// Sets the colour theme before the page draws, so a saved choice does not flash the other theme first.
// Kept in step with applyTheme() in src/lib/theme.ts.
(function () {
  var pref = "system";
  try {
    pref = localStorage.getItem("theme") || "system";
  } catch (e) {
    /* storage blocked: follow the system */
  }
  var dark = pref === "dark" || (pref !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
