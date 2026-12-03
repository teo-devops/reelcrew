"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { GitCompare } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { ErrorState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Label } from "@/components/ui/field";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Benchmark, ReferenceCard } from "@/lib/types";

const fmt = (v: number, unit: string) => `${Number(v.toFixed(2))}${unit ? ` ${unit}` : ""}`;

/** Tabla del benchmark: por medida, media, rango y dispersión; lo compartido y lo que distingue. */
export function BenchmarkTable({ b }: { b: Benchmark }) {
  const label = Object.fromEntries(b.metrics.map((r) => [r.metric, r.label]));
  return (
    <div className="flex flex-col gap-3">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Medida</TableHead>
            <TableHead>Media</TableHead>
            <TableHead>Rango</TableHead>
            <TableHead>Cuánto varía</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {b.metrics.map((r) => (
            <TableRow key={r.metric}>
              <TableCell>{r.label}</TableCell>
              <TableCell className="tabular-nums">{fmt(r.mean, r.unit)}</TableCell>
              <TableCell className="tabular-nums">
                {fmt(r.min, r.unit)} – {fmt(r.max, r.unit)}
              </TableCell>
              <TableCell className="tabular-nums">{Math.round(r.cv * 100)} %</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="text-caption text-text-muted">
        «Cuánto varía» compara las referencias entre sí: hasta un 20 % es algo que comparten (la convención del grupo); por
        encima, algo que distingue a cada una.
      </p>
      <dl className="grid gap-3 md:grid-cols-2">
        <div>
          <dt className="text-caption text-text-muted">Lo que comparten</dt>
          <dd>{b.shared.map((m) => label[m]).join(" · ") || "—"}</dd>
        </div>
        <div>
          <dt className="text-caption text-text-muted">Lo que les distingue</dt>
          <dd>{b.distinct.map((m) => label[m]).join(" · ") || "—"}</dd>
        </div>
        <div>
          <dt className="text-caption text-text-muted">Elementos gráficos comunes</dt>
          <dd>{b.common_graphic_elements.join(" · ") || "—"}</dd>
        </div>
      </dl>
    </div>
  );
}

const schema = z.object({
  ref_ids: z.array(z.string()).min(2, "Marca al menos 2 referencias"),
  title: z.string().trim().min(2, "Pon un título al grupo"),
});
type Values = z.infer<typeof schema>;

/** Comparar varias referencias analizadas (un creador, un competidor, una tendencia). */
export function CompareDialog({ refs, onSaved }: { refs: ReferenceCard[]; onSaved?: () => void }) {
  // Basta con lo medido: la comparación es de cifras
  const ready = refs.filter((r) => r.measured);
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [result, setResult] = useState<Benchmark>();
  const form = useForm<Values>({ resolver: zodResolver(schema), mode: "onChange", defaultValues: { ref_ids: [], title: "" } });
  const { register, control, handleSubmit, formState, reset } = form;
  const err = formState.errors;

  const onOpenChange = (on: boolean) => {
    setOpen(on);
    if (!on) {
      reset();
      setResult(undefined);
      setFailure(undefined);
    }
  };

  const onSubmit = handleSubmit(async (v) => {
    if (result) return; // ya guardada (Enter en «Título» volvería a enviar el formulario)
    setFailure(undefined);
    try {
      setResult(await api.compareReferences({ ref_ids: v.ref_ids, title: v.title.trim() }));
      onSaved?.();
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    }
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger asChild>
        <Button variant="secondary">
          <GitCompare aria-hidden className="size-4" />
          Comparar
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Comparar referencias"
        description="Qué comparten y qué distingue a varias referencias. Las cifras salen de medir los vídeos."
      >
        <form onSubmit={onSubmit} className="flex flex-col gap-6" noValidate>
          <Controller
            control={control}
            name="ref_ids"
            render={({ field }) => (
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-2 text-body font-medium">Referencias (al menos 2)</legend>
                {ready.length < 2 && (
                  <p className="text-caption text-text-muted">
                    Hay {ready.length} referencia{ready.length === 1 ? "" : "s"} medida{ready.length === 1 ? "" : "s"}: sube al menos 2 y espera a que se midan para compararlas.
                  </p>
                )}
                {ready.map((r) => (
                  <div key={r.ref_id} className="flex items-start gap-3">
                    <Checkbox
                      id={`cmp-${r.ref_id}`}
                      checked={field.value.includes(r.ref_id)}
                      onCheckedChange={(on) =>
                        field.onChange(on === true ? [...field.value, r.ref_id] : field.value.filter((x) => x !== r.ref_id))
                      }
                    />
                    <Label htmlFor={`cmp-${r.ref_id}`} className="font-normal break-all">
                      {r.name} <span className="font-mono text-caption text-text-muted">{r.ref_id}</span>
                    </Label>
                  </div>
                ))}
                {err.ref_ids && (
                  <p role="alert" className="text-caption text-danger">
                    {err.ref_ids.message}
                  </p>
                )}
              </fieldset>
            )}
          />
          <Field label="Título" hint="Nombre del grupo, p. ej. «Creadores tech» o «Competencia Q1»." error={err.title?.message}>
            {(a) => <Input {...a} {...register("title")} autoComplete="off" readOnly={Boolean(result)} />}
          </Field>
          {failure && <ErrorState title="No se pudo comparar" message={failure} />}
          {result && (
            <>
              <p role="status" className="text-caption text-status-done-fg">
                Guardada: la encontrarás en «Comparaciones guardadas».
              </p>
              <BenchmarkTable b={result} />
            </>
          )}
          <DialogFooter>
            <Button variant="secondary" onClick={() => onOpenChange(false)}>
              Cerrar
            </Button>
            {result ? (
              // Ya guardada: otra comparación empieza de cero (evita guardar la misma dos veces)
              <Button
                onClick={() => {
                  reset();
                  setResult(undefined);
                }}
              >
                Nueva comparación
              </Button>
            ) : (
              <>
                {!formState.isValid && (
                  <p id="compare-submit-hint" className="mr-auto text-caption text-text-muted">
                    Marca al menos 2 referencias y pon un título.
                  </p>
                )}
                <Button
                  type="submit"
                  disabled={!formState.isValid || formState.isSubmitting}
                  aria-describedby={!formState.isValid ? "compare-submit-hint" : undefined}
                >
                  {formState.isSubmitting ? "Comparando…" : "Comparar"}
                </Button>
              </>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Ver una comparación guardada. */
export function BenchmarkDialog({ b, names = {} }: { b: Benchmark; names?: Record<string, string> }) {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm">
          Ver<span className="sr-only"> la comparación {b.title}</span>
        </Button>
      </DialogTrigger>
      <DialogContent title={b.title} description={b.references.map((r) => names[r] ?? r).join(" · ")}>
        <BenchmarkTable b={b} />
      </DialogContent>
    </Dialog>
  );
}
