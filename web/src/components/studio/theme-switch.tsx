"use client";
import { Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useSyncExternalStore } from "react";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { applyTheme, followSystem, readTheme, THEME_EVENT, type ThemeChoice } from "@/lib/theme";

const OPTIONS = [
  { value: "dark" as ThemeChoice, label: "Tema oscuro", icon: Moon },
  { value: "light" as ThemeChoice, label: "Tema claro", icon: Sun },
  { value: "system" as ThemeChoice, label: "Tema del sistema", icon: Monitor },
];

function subscribe(onChange: () => void) {
  window.addEventListener(THEME_EVENT, onChange);
  return () => window.removeEventListener(THEME_EVENT, onChange);
}

/**
 * Selector de tema (oscuro, el de por defecto / claro / sistema) con iconos, recordado en este navegador. Lee la elección guardada al
 * montarse (cada página monta la barra lateral): sin pasar por «Sistema» antes de marcar la buena.
 */
/** `touch`: botones de 40 px para el dedo (menú móvil). */
export function ThemeSwitch({ touch }: { touch?: boolean }) {
  const choice = useSyncExternalStore(subscribe, readTheme, () => "dark" as ThemeChoice);
  useEffect(() => followSystem(), []);
  return (
    <FilterTabs
      label="Tema"
      value={choice}
      onChange={applyTheme}
      options={OPTIONS}
      iconOnly
      large={touch}
    />
  );
}
