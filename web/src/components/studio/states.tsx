import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/card";
import { cn } from "@/lib/utils";

/** Fallo al cargar o al enviar. Siempre con texto; reintento opcional. */
export function ErrorState({
  title = "Algo ha fallado",
  message,
  onRetry,
  className,
}: {
  title?: string;
  message?: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div role="alert" className={cn("flex flex-col gap-3 rounded-lg border border-danger bg-danger-surface p-4", className)}>
      <p className="font-medium text-danger">{title}</p>
      {message && <p className="text-text">{message}</p>}
      {onRetry && (
        <div>
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Reintentar
          </Button>
        </div>
      )}
    </div>
  );
}

/** No hay nada que mostrar todavía. `children` = acción opcional. */
export function EmptyState({ message, children, className }: { message: string; children?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center gap-4 rounded-lg border border-dashed border-border bg-surface p-8 text-center", className)}>
      <p className="text-text-muted">{message}</p>
      {children}
    </div>
  );
}

/** Cargando: filas esqueleto (`rows`) o un bloque. */
export function LoadingState({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" aria-busy="true" className={cn("flex flex-col gap-3", className)}>
      <span className="sr-only">Cargando…</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  );
}
