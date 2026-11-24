"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowUpRight } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Label } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import type { AssetRef, PlaygroundRun } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

const schema = z.object({
  campaign_id: z.string().min(1, "Elige una campaña"),
  video_id: z.string().min(1, "Elige un vídeo"),
  paths: z.array(z.string()).min(1, "Elige al menos una salida"),
});
type Values = z.infer<typeof schema>;

/**
 * Promover salidas de un run a una campaña: se copian a silver de su rama (campaign-<id>) con la procedencia.
 * Nunca a main ni a bronze.
 */
export function PromoteDialog({ sid, run, outputs }: { sid: string; run: PlaygroundRun; outputs: AssetRef[] }) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();
  const [done, setDone] = useState<string>();
  const empty = (): Values => ({ campaign_id: "", video_id: "", paths: outputs.map((o) => o.path) });
  const { control, handleSubmit, watch, setValue, reset, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: empty(),
  });
  const err = formState.errors;
  const campaignId = watch("campaign_id");
  const campaigns = useApi(api.campaigns, [], { key: "campaigns", refetchOnFocus: false });
  const campaign = useApi(() => (campaignId ? api.campaign(campaignId) : Promise.resolve(null)), [campaignId], {
    key: campaignId ? `campaign:${campaignId}` : undefined,
    refetchOnFocus: false,
  });
  const videos = campaign.data?.videos ?? [];

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial de la campaña");
      return;
    }
    setWhoError(undefined);
    setFailure(undefined);
    try {
      const res = await api.promoteRun(sid, run.run_id, v);
      invalidate(`playground:${sid}`);
      setDone(`${res.promoted.length} fichero(s) copiados a campaign-${v.campaign_id}, vídeo ${v.video_id}.`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // el formulario conserva los datos
    }
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (o) {
          reset(empty()); // las salidas del run pueden haber cambiado desde la última vez
          setDone(undefined);
          setFailure(undefined);
        }
      }}
    >
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm" disabled={!outputs.length}>
          <ArrowUpRight className="size-4" aria-hidden />
          Promover a campaña
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Promover a campaña"
        description="Las salidas elegidas se copian a silver de la rama de la campaña, con su procedencia (sesión, plantilla, semillas, marca). No se toca main ni bronze."
      >
        {done ? (
          <>
            <p role="status" className="text-status-done-fg">
              {done}
            </p>
            <DialogFooter>
              <Button onClick={() => setOpen(false)}>Cerrar</Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
            <div className="grid gap-6 md:grid-cols-2">
              <Controller
                control={control}
                name="campaign_id"
                render={({ field }) => (
                  <Field label="Campaña" error={campaigns.error?.message ?? err.campaign_id?.message}>
                    {(a) => (
                      <Select
                        {...a}
                        value={field.value}
                        onValueChange={(v) => {
                          field.onChange(v);
                          setValue("video_id", "", { shouldValidate: true });
                        }}
                        placeholder={campaigns.loading ? "Cargando campañas…" : "Elige una campaña"}
                        options={(campaigns.data ?? []).map((c) => ({ value: c.campaign_id, label: c.title || c.campaign_id }))}
                      />
                    )}
                  </Field>
                )}
              />
              <Controller
                control={control}
                name="video_id"
                render={({ field }) => (
                  <Field
                    label="Vídeo"
                    hint="Todo entregable lleva el vídeo al que pertenece."
                    error={
                      campaign.error
                        ? campaign.error.message
                        : campaignId && campaign.data && !videos.length
                          ? "La campaña no tiene vídeos"
                          : err.video_id?.message
                    }
                  >
                    {(a) => (
                      <Select
                        {...a}
                        value={field.value}
                        onValueChange={field.onChange}
                        disabled={!videos.length}
                        placeholder={campaignId ? "Elige un vídeo" : "Elige antes la campaña"}
                        options={videos.map((v) => ({ value: v.id, label: `${v.title || v.id} (${v.id})` }))}
                      />
                    )}
                  </Field>
                )}
              />
            </div>
            <Controller
              control={control}
              name="paths"
              render={({ field }) => (
                <fieldset className="flex flex-col gap-2">
                  <legend className="mb-2 text-body font-medium">Salidas</legend>
                  {outputs.map((o) => (
                    <div key={o.path} className="flex items-start gap-3">
                      <Checkbox
                        id={`p-${o.path}`}
                        checked={field.value.includes(o.path)}
                        onCheckedChange={(on) =>
                          field.onChange(on === true ? [...field.value, o.path] : field.value.filter((x) => x !== o.path))
                        }
                      />
                      <Label htmlFor={`p-${o.path}`} className="font-mono text-caption font-normal break-all">
                        {o.path}
                      </Label>
                    </div>
                  ))}
                  {err.paths && (
                    <p role="alert" className="text-caption text-danger">
                      {err.paths.message}
                    </p>
                  )}
                </fieldset>
              )}
            />
            <WhoField who={who} error={whoError} />
            {failure && <ErrorState title="No se pudo promover" message={failure} />}
            <DialogFooter>
              {!formState.isValid && (
                <p id="promote-submit-hint" className="mr-auto text-caption text-text-muted">
                  Elige campaña, vídeo y al menos una salida.
                </p>
              )}
              <Button variant="secondary" onClick={() => setOpen(false)}>
                Cancelar
              </Button>
              <Button
                type="submit"
                disabled={!formState.isValid || formState.isSubmitting}
                aria-describedby={!formState.isValid ? "promote-submit-hint" : undefined}
              >
                {formState.isSubmitting ? "Promoviendo…" : `Promover ${watch("paths").length} fichero(s)`}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
