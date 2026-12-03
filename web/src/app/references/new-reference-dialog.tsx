"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FileDrop } from "@/components/ui/file-drop";
import { api } from "@/lib/api";
import { invalidate } from "@/lib/use-api";

const MB = 1024 * 1024;

const schema = z.object({
  name: z.string().trim().regex(/[a-zA-Z0-9].*[a-zA-Z0-9]/, "Ponle un nombre (p. ej. el creador o la campaña)"),
  note: z.string(),
  video: z.array(z.instanceof(File)).length(1, "Sube el vídeo de referencia"),
});
type Values = z.infer<typeof schema>;

/** Subir un vídeo de referencia: se guarda en la biblioteca y se analiza solo (tarda unos minutos). */
export function NewReferenceDialog() {
  const router = useRouter();
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [progress, setProgress] = useState<number>();
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { name: "", note: "", video: [] },
  });
  const { register, control, handleSubmit, formState } = form;
  const err = formState.errors;

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial");
      return;
    }
    setWhoError(undefined);
    setFailure(undefined);
    const fd = new FormData();
    fd.set("name", v.name.trim());
    fd.set("note", v.note.trim());
    fd.set("file", v.video[0]);
    try {
      setProgress(0);
      const r = await api.uploadReference(fd, setProgress);
      invalidate("references");
      setOpen(false);
      router.push(`/references/${encodeURIComponent(r.ref_id)}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setProgress(undefined);
    }
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus aria-hidden className="size-4" />
          Nueva referencia
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Nueva referencia"
        description="Un vídeo cuyo estilo quieres estudiar o replicar. Se mide (ritmo, subtítulos, rótulos, zooms, transiciones, color, audio) y se lee su línea gráfica."
      >
        <form onSubmit={onSubmit} className="flex flex-col gap-6" noValidate>
          <Controller
            control={control}
            name="video"
            render={({ field }) => (
              <Field label="Vídeo" hint="MP4, MOV o WebM, máx. 500 MB. Mejor el archivo original que una descarga recomprimida." error={err.video?.message}>
                {(a) => (
                  <FileDrop
                    {...a}
                    files={field.value}
                    onChange={field.onChange}
                    accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
                    maxBytes={500 * MB}
                    prompt="Arrastra el vídeo o elígelo"
                  />
                )}
              </Field>
            )}
          />
          <Field label="Nombre" hint="Cómo la reconocerás: el creador, la marca o la campaña." error={err.name?.message}>
            {(a) => <Input {...a} {...register("name")} autoComplete="off" />}
          </Field>
          <Field label="Notas" hint="Opcional: qué te interesa de este vídeo. Se le pasa a la lectura de diseño.">
            {(a) => <Textarea {...a} {...register("note")} rows={2} />}
          </Field>
          <WhoField who={who} error={whoError} />

          {failure && <ErrorState title="No se pudo subir la referencia" message={failure} />}
          <DialogFooter>
            {progress !== undefined && (
              <p className="mr-auto text-caption text-text-muted" aria-live="polite">
                Subiendo… {Math.round(progress * 100)} %
              </p>
            )}
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            {!formState.isValid && progress === undefined && (
              <p id="reference-submit-hint" className="mr-auto text-caption text-text-muted">
                Sube el vídeo y ponle un nombre.
              </p>
            )}
            <Button
              type="submit"
              disabled={!formState.isValid || formState.isSubmitting}
              aria-describedby={!formState.isValid ? "reference-submit-hint" : undefined}
            >
              {formState.isSubmitting ? "Subiendo…" : "Subir y analizar"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
