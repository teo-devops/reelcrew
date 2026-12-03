import type { QAReport } from "@/lib/types";

/**
 * Parecido con el estilo de referencia (control de calidad style_match, ADR-0012). Avisa, no bloquea: se enseña
 * en la Campaña y en el gate final, que es donde la persona decide.
 */
export function StyleMatch({ qa }: { qa: QAReport }) {
  const c = qa.checks.find((x) => x.name === "style_match");
  if (!c) return null;
  const items = c.items ?? [];
  if (!items.length) return <p className="text-caption text-status-done-fg">Estilo de referencia: {c.detail}.</p>;
  return (
    <div className="flex flex-col gap-1 rounded-md bg-status-awaiting-bg p-3 text-caption text-status-awaiting-fg">
      <p className="font-medium">Estilo de referencia: {c.detail}</p>
      <ul className="list-disc pl-6">
        {items.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
      <p>Es una guía, no un error: apruébalo si el cambio está justificado (el material, la interfaz de la red o lo que pide el brief).</p>
    </div>
  );
}
