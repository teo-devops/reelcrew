/** Propuesta de importación en tránsito hacia el editor (solo esta pestaña; si se pierde, se reimporta). */
import type { BrandImport } from "@/lib/types";

const KEY = "studio.brand.import";

export function saveImportDraft(d: BrandImport) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(d));
  } catch {
    /* sin almacenamiento: el editor empieza vacío */
  }
}

export function takeImportDraft(): BrandImport | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as BrandImport) : null;
  } catch {
    return null;
  }
}

export function clearImportDraft() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* nada */
  }
}
