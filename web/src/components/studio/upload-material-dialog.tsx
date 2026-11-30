"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { Upload } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { FileDrop } from "@/components/ui/file-drop";
import { api } from "@/lib/api";
import type { AssetRef } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

const SLUG = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;
const ACCEPT = "video/mp4,video/quicktime,video/webm,image/jpeg,image/png,image/webp,image/heic,audio/*,.mp4,.mov,.webm,.jpg,.jpeg,.png,.webp,.heic,.wav,.mp3,.m4a,.flac,.ass,.srt";
const GB = 1024 * 1024 * 1024;
const today = () => new Date().toISOString().slice(0, 10);

const schema = z.object({
  project: z.string().trim().regex(SLUG, "Letras, números, guiones y guiones bajos (p. ej. lanzamiento-x)"),
  device: z.string().trim().regex(SLUG, "Letras, números, guiones y guiones bajos (p. ej. movil, fx3-a)"),
  date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Fecha AAAA-MM-DD"),
  files: z.array(z.instanceof(File)).min(1, "Elige al menos un fichero"),
});
type Values = z.infer<typeof schema>;
type Row = { name: string; state: "waiting" | "uploading" | "done" | "skipped" | "failed"; progress: number; detail?: string };

const STATE_TONE = { waiting: "pending", uploading: "running", done: "done", skipped: "pending", failed: "failed" } as const;
const STATE_LABEL = { waiting: "En cola", uploading: "Subiendo", done: "Subido", skipped: "Ya existía", failed: "Falló" };

/**
 * Subir material (vídeo, foto, audio) a bronze, con la misma convención que `studio-ingest`:
 * bronze/<proyecto>/<fecha>/<origen>/<fichero>. Un fichero detrás de otro, con su progreso; bronze es
 * inmutable, así que un fichero que ya estaba no se reemplaza. `onUploaded` recibe lo que quedó en bronze.
 */
export function UploadMaterialDialog({
  onUploaded,
  size = "md",
  variant = "primary",
  defaultProject = "",
}: {
  onUploaded?: (assets: AssetRef[]) => void;
  size?: "sm" | "md";
  variant?: "primary" | "secondary";
  defaultProject?: string;
}) {
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [whoError, setWhoError] = useState<string>();
  const projects = useApi(api.materialProjects, [], { key: "assets:projects", refetchOnFocus: false });
  const { register, control, handleSubmit, formState, reset } = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onChange",
    defaultValues: { project: defaultProject, device: "", date: today(), files: [] },
  });
  const err = formState.errors;
  const finished = rows.length > 0 && !busy;

  const setRow = (i: number, patch: Partial<Row>) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const onSubmit = handleSubmit(async (v) => {
    if (!who.commit()) {
      setWhoError("Indica tu nombre: queda en el historial del lago");
      return;
    }
    setWhoError(undefined);
    setBusy(true);
    setRows(v.files.map((f) => ({ name: f.name, state: "waiting", progress: 0 })));
    const uploaded: AssetRef[] = [];
    for (const [i, f] of v.files.entries()) {
      setRow(i, { state: "uploading" });
      const fd = new FormData();
      fd.set("project", v.project.trim());
      fd.set("device", v.device.trim());
      fd.set("date", v.date);
      fd.set("file", f);
      try {
        const res = await api.uploadMaterial(fd, (p) => setRow(i, { progress: p }));
        uploaded.push(res.asset);
        const dims = res.probe.width ? ` · ${res.probe.width}×${res.probe.height}` : "";
        const dur = res.probe.duration_s ? ` · ${res.probe.duration_s.toFixed(1)} s` : "";
        setRow(i, { state: res.skipped ? "skipped" : "done", progress: 1, detail: `${res.asset.path}${dur}${dims}` });
      } catch (e) {
        setRow(i, { state: "failed", detail: e instanceof Error ? e.message : String(e) }); // sigue con el resto
      }
    }
    invalidate("assets");
    setBusy(false);
    if (uploaded.length) onUploaded?.(uploaded);
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (busy) return; // no se cierra a mitad de una subida
        setOpen(o);
        if (o) {
          reset({ project: defaultProject, device: "", date: today(), files: [] });
          setRows([]);
        }
      }}
    >
      <DialogTrigger asChild>
        <Button variant={variant} size={size}>
          <Upload className="size-4" aria-hidden />
          Subir material
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Subir material"
        description="Vídeos, fotos y audio originales a bronze (inmutable): bronze/<proyecto>/<fecha>/<origen>/<fichero>, con su huella (sha256) y su ficha técnica. Un grafismo o subtítulos hechos fuera (.ass, .srt) entran como capa del vídeo. Los RAW de cámara (BRAW, R3D) se ingestan con studio-ingest."
      >
        <form
          // El diálogo va en un portal, pero React propaga el submit por el árbol de componentes: sin esto,
          // usado dentro del formulario de Nueva campaña, «Subir material» enviaría también la campaña.
          onSubmit={(e) => {
            e.stopPropagation();
            void onSubmit(e);
          }}
          noValidate
          className="flex flex-col gap-6"
        >
          <div className="grid gap-4 md:grid-cols-3">
            <Field label="Proyecto" hint="Existente o nuevo." error={err.project?.message}>
              {(a) => (
                <>
                  <Input {...a} {...register("project")} list="material-projects" autoComplete="off" className="font-mono" />
                  <datalist id="material-projects">
                    {(projects.data ?? []).map((p) => (
                      <option key={p} value={p} />
                    ))}
                  </datalist>
                </>
              )}
            </Field>
            <Field label="Origen" hint="Cámara o fuente: movil, fx3-a…" error={err.device?.message}>
              {(a) => <Input {...a} {...register("device")} autoComplete="off" className="font-mono" />}
            </Field>
            <Field label="Fecha de grabación" error={err.date?.message}>
              {(a) => <Input {...a} {...register("date")} type="date" />}
            </Field>
          </div>
          <Controller
            control={control}
            name="files"
            render={({ field }) => (
              <Field
                label="Ficheros"
                hint="MP4, MOV o WebM (hasta 4 GB), JPG, PNG, WebP o HEIC (50 MB), audio (500 MB) y grafismo o subtítulos ASS o SRT (20 MB)."
                error={err.files?.message}
              >
                {(a) => (
                  <FileDrop
                    {...a}
                    files={field.value}
                    onChange={field.onChange}
                    accept={ACCEPT}
                    multiple
                    maxBytes={4 * GB}
                    disabled={busy}
                    prompt="Arrastra vídeos, fotos, audio, grafismo o subtítulos (.ass, .srt), o elígelos"
                  />
                )}
              </Field>
            )}
          />
          <WhoField who={who} error={whoError} />
          {rows.length > 0 && (
            <ul aria-label="Progreso de la subida" aria-live="polite" className="flex flex-col gap-2">
              {rows.map((r, i) => (
                <li key={`${i}:${r.name}`} className="flex flex-col gap-1 rounded-md border border-border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-caption">{r.name}</span>
                    <StatusBadge status={STATE_TONE[r.state]}>
                      {r.state === "uploading" ? `${STATE_LABEL.uploading} ${Math.round(r.progress * 100)} %` : STATE_LABEL[r.state]}
                    </StatusBadge>
                  </div>
                  {r.detail && (
                    <p className={r.state === "failed" ? "text-caption text-danger" : "font-mono text-caption break-all text-text-muted"}>
                      {r.detail}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
          {finished && rows.every((r) => r.state === "failed") && (
            <ErrorState title="No se subió ningún fichero" message="Revisa el motivo de cada uno arriba." />
          )}
          <DialogFooter>
            {!formState.isValid && !finished && (
              <p id="upload-submit-hint" className="mr-auto text-caption text-text-muted">
                Indica proyecto, origen y fecha, y elige los ficheros.
              </p>
            )}
            <Button variant="secondary" onClick={() => setOpen(false)} disabled={busy}>
              {finished ? "Cerrar" : "Cancelar"}
            </Button>
            {!finished && (
              <Button
                type="submit"
                disabled={!formState.isValid || busy}
                aria-describedby={!formState.isValid ? "upload-submit-hint" : undefined}
              >
                {busy ? "Subiendo…" : "Subir material"}
              </Button>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
