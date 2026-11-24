"use client";
import { useEffect, useSyncExternalStore } from "react";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { applyTheme, followSystem, readTheme, THEME_EVENT, type ThemeChoice } from "@/lib/theme";

const OPTIONS: { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "Sistema" },
  { value: "light", label: "Claro" },
  { value: "dark", label: "Oscuro" },
];

function subscribe(onChange: () => void) {
  window.addEventListener(THEME_EVENT, onChange);
  return () => window.removeEventListener(THEME_EVENT, onChange);
}

/**
 * Selector de tema (Sistema / Claro / Oscuro), recordado en este navegador. Lee la elección guardada al
 * montarse (cada página monta la barra lateral): sin pasar por «Sistema» antes de marcar la buena.
 */
export function ThemeSwitch() {
  const choice = useSyncExternalStore(subscribe, readTheme, () => "system" as ThemeChoice);
  useEffect(() => followSystem(), []);
  return (
    <FilterTabs
      label="Tema"
      value={choice}
      onChange={applyTheme}
      options={OPTIONS}
      className="grid w-full grid-cols-3"
    />
  );
}
