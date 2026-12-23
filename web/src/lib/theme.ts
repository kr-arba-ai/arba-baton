export type Theme = "light" | "dark" | "system";

const dark = matchMedia("(prefers-color-scheme: dark)");

export const savedTheme = (): Theme => {
  const saved = localStorage.getItem("baton.theme");
  return saved === "dark" || saved === "system" ? saved : "light";
};

export function applyTheme(theme: Theme = savedTheme()) {
  localStorage.setItem("baton.theme", theme);
  const isDark = theme === "dark" || (theme === "system" && dark.matches);
  document.documentElement.dataset.theme = isDark ? "dark" : "light";
}

dark.addEventListener("change", () => applyTheme());
