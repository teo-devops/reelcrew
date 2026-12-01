import { StatusBadge } from "@/components/studio/status-badge";
import type { ReferenceCard } from "@/lib/types";

/** Estado de una referencia, igual en la lista y en la ficha. */
export function ReferenceBadge({ card }: { card: ReferenceCard }) {
  const running = card.stage === "measuring" || card.stage === "reading";
  if (card.archived) return <StatusBadge status="skipped">Archivada</StatusBadge>;
  if (running) return <StatusBadge status="running">Analizando</StatusBadge>;
  if (card.analyzed) return <StatusBadge status="done">Lista</StatusBadge>;
  if (card.measured) return <StatusBadge status="awaiting_approval">Solo medida</StatusBadge>;
  return <StatusBadge status="pending">Sin analizar</StatusBadge>;
}
