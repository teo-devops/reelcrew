"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { api } from "@/lib/api";
import { invalidate } from "@/lib/use-api";

const schema = z.object({ title: z.string().trim().min(1, "Ponle un título").max(120, "Máximo 120 caracteres") });
type Values = z.infer<typeof schema>;

export function NewSessionDialog() {
  const router = useRouter();
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [whoError, setWhoError] = useState<string>();
  const { register, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { title: "" },
  });

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: tu playground es la rama playground-<tu nombre>");
      return;
    }
    setWhoError(undefined);
    setFailure(undefined);
    try {
      const res = await api.createPlaygroundSession(v.title.trim());
      invalidate("playground");
      setOpen(false);
      router.push(`/playground/${encodeURIComponent(res.sid)}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // el formulario conserva los datos
    }
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus className="size-4" aria-hidden />
          Nueva sesión
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Nueva sesión"
        description="Una sesión agrupa runs y mockups sobre un tema. Todo queda en tu rama de playground: nada llega a una campaña hasta que lo promuevas."
      >
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
          <Field label="Título" hint="P. ej. «Fondos para el hook de julio»." error={formState.errors.title?.message}>
            {(a) => <Input {...a} {...register("title")} autoComplete="off" />}
          </Field>
          <WhoField who={who} error={whoError} />
          {failure && <ErrorState title="No se pudo crear la sesión" message={failure} />}
          <DialogFooter>
            {!formState.isValid && (
              <p id="session-submit-hint" className="mr-auto text-caption text-text-muted">
                Ponle un título para crearla.
              </p>
            )}
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="submit"
              disabled={!formState.isValid || formState.isSubmitting}
              aria-describedby={!formState.isValid ? "session-submit-hint" : undefined}
            >
              {formState.isSubmitting ? "Creando…" : "Crear sesión"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
