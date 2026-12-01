"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Pause, Play, XCircle } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Textarea } from "@/components/ui/field";
import { api } from "@/lib/api";
import { invalidate } from "@/lib/use-api";

const schema = z.object({ reason: z.string().trim().min(1, "Explica por qué: queda en el historial de la campaña") });
type Values = z.infer<typeof schema>;

/**
 * Pausar, reanudar o cancelar una campaña en marcha. En pausa no se lanza trabajo nuevo (lo que corre
 * termina); cancelar es definitivo, cierra sus gates y no publica nada en gold.
 */
export function CampaignControl({
  campaignId,
  paused,
  onChanged,
}: {
  campaignId: string;
  paused: boolean;
  onChanged: () => void;
}) {
  const who = useWho();
  const [busy, setBusy] = useState<"pause" | "resume" | null>(null);
  const [failure, setFailure] = useState<string>();
  const [open, setOpen] = useState(false);
  const [dialogFailure, setDialogFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();
  const { register, handleSubmit, formState, reset } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { reason: "" },
  });

  const toggle = async () => {
    if (!who.commit()) {
      setFailure("Indica tu nombre (en «Por revisar» o en cualquier formulario): queda en el historial");
      return;
    }
    const action = paused ? "resume" : "pause";
    setBusy(action);
    setFailure(undefined);
    try {
      await api.controlCampaign(campaignId, action);
      invalidate("campaigns");
      onChanged();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const cancel = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial");
      return;
    }
    setWhoError(undefined);
    setDialogFailure(undefined);
    try {
      await api.controlCampaign(campaignId, "cancel", v.reason.trim());
      invalidate("campaigns");
      invalidate("inbox");
      setOpen(false);
      onChanged();
    } catch (e) {
      setDialogFailure(e instanceof Error ? e.message : String(e)); // el formulario conserva el motivo
    }
  });

  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" onClick={() => void toggle()} disabled={busy !== null}>
          {paused ? <Play className="size-4" aria-hidden /> : <Pause className="size-4" aria-hidden />}
          {busy === "pause" ? "Pausando…" : busy === "resume" ? "Reanudando…" : paused ? "Reanudar" : "Pausar"}
        </Button>
        <Dialog
          open={open}
          onOpenChange={(o) => {
            setOpen(o);
            if (o) {
              reset({ reason: "" });
              setDialogFailure(undefined);
            }
          }}
        >
          <DialogTrigger asChild>
            <Button variant="danger">
              <XCircle className="size-4" aria-hidden />
              Cancelar campaña
            </Button>
          </DialogTrigger>
          <DialogContent
            title="Cancelar la campaña"
            description="Es definitivo: lo que esté en marcha se detiene, los gates pendientes se cierran como cancelados y no se publica nada en gold. Lo ya producido sigue en la rama de la campaña."
          >
            <form onSubmit={cancel} noValidate className="flex flex-col gap-6">
              <Field label="Motivo" error={formState.errors.reason?.message}>
                {(a) => <Textarea {...a} {...register("reason")} rows={3} />}
              </Field>
              <WhoField who={who} error={whoError} />
              {dialogFailure && <ErrorState title="No se pudo cancelar" message={dialogFailure} />}
              <DialogFooter>
                {!formState.isValid && (
                  <p id="cancel-submit-hint" className="mr-auto text-caption text-text-muted">
                    Escribe el motivo para cancelar.
                  </p>
                )}
                <Button variant="secondary" onClick={() => setOpen(false)}>
                  Volver
                </Button>
                <Button
                  type="submit"
                  variant="danger"
                  disabled={!formState.isValid || formState.isSubmitting}
                  aria-describedby={!formState.isValid ? "cancel-submit-hint" : undefined}
                >
                  {formState.isSubmitting ? "Cancelando…" : "Cancelar campaña"}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
      </div>
      {failure && <ErrorState title="No se pudo cambiar la campaña" message={failure} />}
    </div>
  );
}
