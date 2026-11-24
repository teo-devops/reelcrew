import { STATUS_LABEL } from "@/lib/format";
import type { TaskStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export const STATUS_TONE: Record<TaskStatus, string> = {
  pending: "bg-status-pending-bg text-status-pending-fg",
  running: "bg-status-running-bg text-status-running-fg",
  awaiting_approval: "bg-status-awaiting-bg text-status-awaiting-fg",
  done: "bg-status-done-bg text-status-done-fg",
  failed: "bg-status-failed-bg text-status-failed-fg",
  rejected: "bg-status-rejected-bg text-status-rejected-fg",
  skipped: "bg-status-pending-bg text-status-pending-fg",
};

/**
 * Estado de una tarea: color del theme y SIEMPRE un texto (el color nunca va solo).
 * `children` sustituye la etiqueta (p.ej. un contador de gates); si no, se usa la del estado.
 */
export function StatusBadge({
  status,
  className,
  children,
}: {
  status: TaskStatus;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-sm px-2 text-caption font-medium whitespace-nowrap",
        STATUS_TONE[status] ?? STATUS_TONE.pending,
        className,
      )}
    >
      {children ?? STATUS_LABEL[status] ?? status}
    </span>
  );
}
