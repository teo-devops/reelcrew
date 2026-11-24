"use client";
/*
 * Copiado de github.com/Augani/openreel-video@b358fabb45ed
 *   apps/web/src/components/editor/inspector/looks/compare-context.tsx
 * SPDX-License-Identifier: MIT · Copyright (c) 2024-2026 Augustus Otu and Contributors
 * Cambios: textos en español; clases con los tokens de theme.css.
 */
import React, { createContext, useContext, useMemo, useState } from "react";

interface LookCompare {
  compare: boolean;
  setCompare: (value: boolean) => void;
}

const LookCompareContext = createContext<LookCompare | null>(null);

/** One before / after switch for every card section of the Color tab (looks, LUTs, saved looks, white balance). */
export const LookCompareProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [compare, setCompare] = useState(false);
  const value = useMemo(() => ({ compare, setCompare }), [compare]);
  return <LookCompareContext.Provider value={value}>{children}</LookCompareContext.Provider>;
};

/** The shared switch; outside a provider each caller keeps its own. */
export function useLookCompare(): LookCompare {
  const shared = useContext(LookCompareContext);
  const [local, setLocal] = useState(false);
  return shared ?? { compare: local, setCompare: setLocal };
}

/** The toggle button. Every instance drives the same state, so the sections stay in step. */
export const CompareToggle: React.FC<{ testId: string }> = ({ testId }) => {
  const { compare, setCompare } = useLookCompare();
  return (
    <button
      type="button"
      aria-pressed={compare}
      aria-label="Comparar A y B"
      title="Muestra cada par lado a lado (A a la izquierda, B a la derecha)"
      data-testid={testId}
      onClick={() => setCompare(!compare)}
      className={`h-8 shrink-0 cursor-pointer rounded-md border px-3 text-caption font-medium ${
        compare ? "border-primary bg-status-running-bg text-status-running-fg" : "border-border bg-surface text-text-muted hover:text-text"
      }`}
    >
      A / B
    </button>
  );
};
