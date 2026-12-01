(() => {
  const storageKey = "pathfinder-theme";
  const validThemes = new Set(["light", "dark"]);
  const root = document.documentElement;

  function syncThemeControls(theme) {
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      const targetTheme = theme === "dark" ? "light" : "dark";
      const label = `Switch to ${targetTheme} mode`;
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
      button.setAttribute("aria-pressed", String(theme === "dark"));
    });

    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) {
      themeColor.content = theme === "dark" ? "#0b1023" : "#f7f8fc";
    }
  }

  function applyTheme(theme) {
    if (!validThemes.has(theme)) {
      throw new Error("Unsupported theme.");
    }

    root.dataset.theme = theme;
    root.style.colorScheme = theme;
    syncThemeControls(theme);
  }

  let initialTheme = "";
  try {
    initialTheme = localStorage.getItem(storageKey);
  } catch (_error) {
    // Continue with the system preference when browser storage is unavailable.
  }

  if (!validThemes.has(initialTheme)) {
    initialTheme = window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }
  applyTheme(initialTheme);
  document.addEventListener("DOMContentLoaded", () => {
    syncThemeControls(root.dataset.theme);
  }, { once: true });

  window.PathfinderTheme = Object.freeze({
    current: () => root.dataset.theme,
    toggle: () => {
      const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(nextTheme);
      localStorage.setItem(storageKey, nextTheme);
      return nextTheme;
    },
  });
})();