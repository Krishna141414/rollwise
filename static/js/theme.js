// Loaded in <head> without defer, so the right theme is set before the first paint.
(() => {
  const root = document.documentElement;
  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  let choice = "system";

  try {
    choice = localStorage.getItem("theme") ?? "system";
  } catch {
    // Storage can be blocked. The switch then works until the page is closed.
  }

  function apply() {
    const dark = choice === "dark" || (choice === "system" && systemDark.matches);
    root.dataset.bsTheme = dark ? "dark" : "light";
    root.dataset.themeChoice = choice;
    for (const button of document.querySelectorAll("[data-set-theme]")) {
      button.setAttribute("aria-pressed", button.dataset.setTheme === choice);
    }
    document.dispatchEvent(new Event("themechange"));
  }

  root.classList.add("js");
  apply();
  document.addEventListener("DOMContentLoaded", apply);
  systemDark.addEventListener("change", apply);

  addEventListener("storage", (event) => {
    if (event.key === "theme") {
      choice = event.newValue ?? "system";
      apply();
    }
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-set-theme]");
    if (!button) return;
    choice = button.dataset.setTheme;
    try {
      localStorage.setItem("theme", choice);
    } catch {
      // Same as above.
    }
    apply();
  });
})();
