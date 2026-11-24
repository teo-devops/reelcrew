import { cn } from "@/lib/utils";

/**
 * Cabecera de página, igual en todas: título (h1), descripción opcional y acciones a la derecha.
 * `eyebrow` = sección a la que pertenece la página (Producción, Biblioteca, Sistema).
 */
export function PageHeader({
  title,
  description,
  eyebrow,
  actions,
  className,
  children,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  eyebrow?: string;
  actions?: React.ReactNode;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <header className={cn("flex flex-col gap-3", className)}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          {eyebrow && <p className="text-caption font-medium uppercase tracking-wide text-text-muted">{eyebrow}</p>}
          <h1 className="text-title font-medium">{title}</h1>
          {description && <p className="max-w-prose text-text-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </header>
  );
}

/** Sección con título (h2) unido por aria-labelledby y acción opcional a la derecha. */
export function Section({
  id,
  title,
  description,
  action,
  className,
  children,
}: {
  id: string;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-labelledby={`${id}-title`} className={cn("flex flex-col gap-3", className)}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h2 id={`${id}-title`} className="text-section font-medium">
            {title}
          </h2>
          {description && <p className="text-caption text-text-muted">{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
