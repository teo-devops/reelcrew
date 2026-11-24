/**
 * Tema de la web: Sistema (sigue al sistema operativo), Claro u Oscuro. La elección se guarda en este
 * navegador; el atributo `data-theme` de <html> lo pone THEME_SCRIPT antes de pintar (sin parpadeo).
 */
export type ThemeChoice = "system" | "light" | "dark";
export const THEME_KEY = "studio.theme";
export const THEME_EVENT = "studio:theme";

/** Se inyecta en <head>: resuelve el tema antes del primer pintado. Sin dependencias, a prueba de errores. */
export const THEME_SCRIPT = `(function(){try{var c=localStorage.getItem("${THEME_KEY}")||"system";var d=c==="dark"||(c==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light"}catch(e){}})()`;

export function readTheme(): ThemeChoice {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

function systemDark(): boolean {
  return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
}

/** Aplica y recuerda la elección. Los lienzos (forma de onda…) escuchan THEME_EVENT para repintarse. */
export function applyTheme(choice: ThemeChoice): void {
  try {
    if (choice === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, choice);
  } catch {
    /* sin almacenamiento: vale para esta visita */
  }
  const dark = choice === "dark" || (choice === "system" && systemDark());
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  window.dispatchEvent(new Event(THEME_EVENT));
}

/** Con «Sistema», sigue los cambios del sistema operativo en vivo. Devuelve la baja. */
export function followSystem(): () => void {
  if (typeof matchMedia !== "function") return () => {};
  const mq = matchMedia("(prefers-color-scheme: dark)");
  const on = () => readTheme() === "system" && applyTheme("system");
  mq.addEventListener("change", on);
  return () => mq.removeEventListener("change", on);
}
