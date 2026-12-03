"use client";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Panel lateral modal (menú en móvil): el mismo diálogo de Radix que `dialog.tsx` (foco atrapado, Escape y tocar
 * fuera cierran, el foco vuelve al botón que lo abrió), pegado al borde izquierdo y a toda la altura.
 */
export const Sheet = DialogPrimitive.Root;
export const SheetTrigger = DialogPrimitive.Trigger;
export const SheetClose = DialogPrimitive.Close;

export function SheetContent({
  title,
  closeLabel = "Cerrar",
  className,
  children,
  ...p
}: React.ComponentProps<typeof DialogPrimitive.Content> & { title: string; closeLabel?: string }) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-scrim" />
      <DialogPrimitive.Content
        aria-describedby={undefined}
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-[min(85vw,var(--layout-nav))] flex-col border-r border-border bg-surface",
          className,
        )}
        {...p}
      >
        <div className="flex h-14 items-center justify-between gap-4 px-4">
          <DialogPrimitive.Title className="text-section font-medium">{title}</DialogPrimitive.Title>
          <DialogPrimitive.Close
            aria-label={closeLabel}
            className="inline-flex size-10 cursor-pointer items-center justify-center rounded-md text-text-muted hover:bg-surface-muted hover:text-text"
          >
            <X className="size-5" aria-hidden />
          </DialogPrimitive.Close>
        </div>
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}
