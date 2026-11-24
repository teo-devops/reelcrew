'use client';
/*
 * Copiado de github.com/pireel/pireel@51fb48795c67
 *   packages/ui/src/media-viewer.tsx
 * SPDX-License-Identifier: MIT · Copyright (c) pireel contributors (packages/ui, MIT)
 * Cambios: Dialog de @radix-ui/react-dialog; textos en español en lugar de su i18n; colores con los tokens de theme.css (scrim).
 */
import type { ReactNode } from 'react';
import { ChevronLeft, ChevronRight, XIcon } from 'lucide-react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { cn } from '@/lib/utils';

const ui = { close: 'Cerrar', previous: 'Anterior', next: 'Siguiente' };

/**
 * Full-screen preview of one image, video or other piece of media. The caller renders the media and
 * any actions; this owns the dark backdrop, the close button, previous/next, Escape and focus.
 * A click on the backdrop closes it.
 */
export function MediaViewer({
  label,
  onClose,
  onPrevious,
  onNext,
  footer,
  className,
  children,
}: {
  /** Accessible name of the viewer, e.g. "Image preview". */
  label: string;
  onClose: () => void;
  /** Shown as the left arrow (and bound to ←) when there is an earlier item. */
  onPrevious?: () => void;
  onNext?: () => void;
  /** Caption and actions under the media. */
  footer?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const closeOnBackdrop = (event: React.MouseEvent) => { if (event.target === event.currentTarget) onClose(); };
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[100] bg-scrim" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          onKeyDown={(event) => {
            if (event.key === 'ArrowLeft' && onPrevious) { event.preventDefault(); onPrevious(); }
            else if (event.key === 'ArrowRight' && onNext) { event.preventDefault(); onNext(); }
          }}
          onClick={closeOnBackdrop}
          className={cn('fixed inset-0 z-[100] flex flex-col outline-none', className)}
        >
          <DialogPrimitive.Title className="sr-only">{label}</DialogPrimitive.Title>
          <div className="flex shrink-0 justify-end p-3" onClick={closeOnBackdrop}>
            <DialogPrimitive.Close aria-label={ui.close} className="rounded-md p-2 text-on-scrim hover:bg-surface/10 hover:text-on-scrim">
              <XIcon size={20} />
            </DialogPrimitive.Close>
          </div>
          <div className="relative flex min-h-0 flex-1 items-center justify-center px-16" onClick={closeOnBackdrop}>
            {children}
            {onPrevious && (
              <button type="button" onClick={onPrevious} aria-label={ui.previous} className="absolute left-4 rounded-full bg-surface/10 p-2 text-on-scrim hover:bg-surface/20">
                <ChevronLeft size={22} />
              </button>
            )}
            {onNext && (
              <button type="button" onClick={onNext} aria-label={ui.next} className="absolute right-4 rounded-full bg-surface/10 p-2 text-on-scrim hover:bg-surface/20">
                <ChevronRight size={22} />
              </button>
            )}
          </div>
          <div className="mx-auto flex min-h-14 w-full max-w-3xl shrink-0 items-center justify-center gap-3 px-6 py-4 text-body text-on-scrim" onClick={closeOnBackdrop}>
            {footer}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** A quiet button for the viewer's footer. */
export const mediaViewerAction = 'inline-flex shrink-0 items-center gap-1.5 rounded-md bg-surface/10 px-3 py-1.5 text-caption text-on-scrim hover:bg-surface/20';
