import Link from "next/link";
import { cn } from "@/lib/utils";

/**
 * Cifra clave: la etiqueta pequeña y apagada, el número grande (el foco) y una nota opcional.
 * Con `href` toda la cifra es un enlace a la página que la explica.
 */
export function Stat({
  label,
  value,
  note,
  href,
  tone = "default",
}: {
  label: string;
  value: React.ReactNode;
  note?: React.ReactNode;
  href?: string;
  tone?: "default" | "attention";
}) {
  const body = (
    <>
      <span className="text-caption font-medium uppercase tracking-wide text-text-muted">{label}</span>
      <span
        className={cn(
          "text-title font-medium tabular-nums",
          tone === "attention" ? "text-status-awaiting-fg" : "text-text",
        )}
      >
        {value}
      </span>
      {note && <span className="text-caption text-text-muted">{note}</span>}
    </>
  );
  const cls = "flex flex-col gap-1 rounded-lg border border-border bg-surface p-4";
  return href ? (
    <Link href={href} className={cn(cls, "transition-colors hover:border-primary")}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

/** Fila de cifras: 2 columnas en móvil, 4 en escritorio. */
export function StatRow({ children }: { children: React.ReactNode }) {
  return <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{children}</div>;
}
