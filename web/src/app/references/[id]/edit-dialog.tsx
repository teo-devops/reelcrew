"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Pencil, RefreshCw, RotateCcw } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { api } from "@/lib/api";
import type { ReferenceCard } from "@/lib/types";

const schema = z.object({
  name: z.string().trim().min(1, "Pon un nombre").max(80, "Máximo 80 caracteres"),
  note: z.string().max(1000, "Máximo 1000 caracteres"),
});
type Values = z.infer<typeof schema>;

/** Renombrar, cambiar la nota o archivar una referencia. */
export function EditReferenceDialog({ card, onSaved }: { card: ReferenceCard; onSaved: () => void }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();
  const [archiving, setArchiving] = useState(false);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    values: { name: card.name, note: card.note },
  });
  const { register, handleSubmit, formState } = form;
  const err = formState.errors;
  const canSave = formState.isValid && formState.isDirty;

  const save = async (body: { name?: string; note?: string; archived?: boolean }) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial");
      return;
    }
    setWhoError(undefined);
    setFailure(undefined);
    try {
      await api.updateReference(card.ref_id, body);
      onSaved();
      setOpen(false);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    }
  };
  const onSubmit = handleSubmit((v) => save({ name: v.name.trim(), note: v.note.trim() }));
  const archive = async () => {
    setArchiving(true);
    await save({ archived: true });
    setArchiving(false);
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary">
          <Pencil aria-hidden className="size-4" />
          Editar
        </Button>
      </DialogTrigger>
      <DialogContent title="Editar referencia" description="El vídeo no cambia: las campañas que la usan la siguen encontrando.">
        <form onSubmit={onSubmit} className="flex flex-col gap-6" noValidate>
          <Field label="Nombre" error={err.name?.message}>
            {(a) => <Input {...a} {...register("name")} autoComplete="off" />}
          </Field>
          <Field label="Notas" hint="Qué te interesa de este vídeo." error={err.note?.message}>
            {(a) => <Textarea {...a} {...register("note")} rows={3} />}
          </Field>
          <WhoField who={who} error={whoError} />
          <div className="flex flex-col gap-2 rounded-md border border-border p-3">
            <p className="text-caption text-text-muted">
              Archivar la quita de la biblioteca y de los selectores de campaña. Se puede restaurar desde «Archivadas».
              {formState.isDirty && " Guarda antes los cambios de nombre o notas: al archivar se descartan."}
            </p>
            <div>
              <Button variant="secondary" size="sm" onClick={archive} disabled={archiving}>
                {archiving ? "Archivando…" : "Archivar referencia"}
              </Button>
            </div>
          </div>
          {failure && <ErrorState title="No se pudo guardar" message={failure} />}
          <DialogFooter>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            {!canSave && (
              <p id="edit-submit-hint" className="mr-auto text-caption text-text-muted">
                Cambia el nombre o las notas para guardar.
              </p>
            )}
            <Button
              type="submit"
              disabled={!canSave || formState.isSubmitting}
              aria-describedby={!canSave ? "edit-submit-hint" : undefined}
            >
              {formState.isSubmitting ? "Guardando…" : "Guardar"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Volver a analizar: mide de nuevo y vuelve a pedir la descripción de la línea gráfica (unos minutos). */
export function ReanalyzeDialog({ refId, onStarted }: { refId: string; onStarted: () => void }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();

  const launch = async () => {
    if (!who.commit()) return setWhoError("Indica tu nombre: queda en el historial");
    setWhoError(undefined);
    setFailure(undefined);
    setBusy(true);
    try {
      await api.reanalyzeReference(refId);
      onStarted();
      setOpen(false);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm">
          <RefreshCw aria-hidden className="size-4" />
          Volver a analizar
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Volver a analizar"
        description="Se mide de nuevo el vídeo y se vuelve a describir su línea gráfica. Tarda unos minutos; la ficha se actualiza sola."
      >
        <div className="flex flex-col gap-6">
          <WhoField who={who} error={whoError} />
          {failure && <ErrorState title="No se pudo lanzar el análisis" message={failure} />}
          <DialogFooter>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            <Button onClick={launch} disabled={busy}>
              {busy ? "Lanzando…" : "Analizar"}
            </Button>
          </DialogFooter>
        </div>
      </DialogContent>
    </Dialog>
  );
}

/** Restaurar una referencia archivada: vuelve a la biblioteca y a los selectores de campaña. */
export function RestoreDialog({ refId, onRestored }: { refId: string; onRestored: () => void }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();

  const launch = async () => {
    if (!who.commit()) return setWhoError("Indica tu nombre: queda en el historial");
    setWhoError(undefined);
    setFailure(undefined);
    setBusy(true);
    try {
      await api.updateReference(refId, { archived: false });
      onRestored();
      setOpen(false);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <RotateCcw aria-hidden className="size-4" />
          Restaurar
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Restaurar referencia"
        description="Vuelve a la biblioteca y a los selectores de campaña, con su análisis tal cual."
      >
        <div className="flex flex-col gap-6">
          <WhoField who={who} error={whoError} />
          {failure && <ErrorState title="No se pudo restaurar" message={failure} />}
          <DialogFooter>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            <Button onClick={launch} disabled={busy}>
              {busy ? "Restaurando…" : "Restaurar"}
            </Button>
          </DialogFooter>
        </div>
      </DialogContent>
    </Dialog>
  );
}
