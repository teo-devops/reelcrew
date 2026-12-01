"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { api, ApiError, reviewer, setReviewer } from "@/lib/api";
import type { GateKind } from "@/lib/types";
import { invalidate } from "@/lib/use-api";
import { ErrorState } from "./states";

type Choice = "approve" | "reject" | "retry" | "skip" | "abort";

/** Lo decidido, en las palabras que se leen al volver a la campaña. */
const DECISION_WORD: Record<string, string> = {
  approve: "aprobado",
  reject: "cambios pedidos",
  retry: "tarea reintentada",
  skip: "tarea saltada",
  abort: "entregable abortado",
  "budget-approve": "presupuesto ampliado",
  "budget-reject": "entregable parado",
  "resolve-session-approve": "renderizado desde Resolve",
  "resolve-session-skip": "seguido sin Resolve",
};

/**
 * Decisión de una revisión: aprobar, o pedir cambios con notas (obligatorias: son lo que el estudio rehace).
 * Gate de fallo: reintentar, saltar la tarea (solo si nada depende de ella) o abortar el entregable.
 * Gate de presupuesto: ampliar o parar (con notas). Quien revisa se identifica por nombre hasta que haya SSO.
 */
export function GateDecision({
  gateId,
  kind = "task",
  canSkip = false,
  onDecided,
  onStale,
}: {
  gateId: string;
  kind?: GateKind;
  /** Gate de fallo: la tarea no tiene dependientes y se puede seguir sin ella. */
  canSkip?: boolean;
  /** `decision` = lo decidido en palabras, como en DECISION_WORD (aprobado, tarea reintentada, presupuesto ampliado…). */
  onDecided: (approved: boolean, decision: string) => void;
  /** El gate ya no está pendiente (lo resolvió otra persona o Kitsu): recargar. */
  onStale?: () => void;
}) {
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<{ name?: string; notes?: string }>({});
  const [sending, setSending] = useState<null | Choice>(null);
  const [failure, setFailure] = useState<string>();

  useEffect(() => setName(reviewer()), []);

  async function decide(choice: Choice) {
    const approved = choice === "approve" || choice === "retry" || (choice === "skip" && kind === "task-failed");
    const action = kind === "task-failed" || (kind === "resolve-session" && choice === "skip") ? choice : "";
    const errs: typeof errors = {};
    if (!name.trim()) errs.name = "Indica quién revisa";
    if ((choice === "reject" || choice === "abort") && !notes.trim())
      errs.notes =
        kind === "budget"
          ? "Para parar hacen falta notas: quedan en el historial"
          : choice === "abort"
            ? "Para abortar hace falta un motivo: queda en el historial"
            : "Para pedir cambios hacen falta notas: son lo que el estudio rehace";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSending(choice);
    setFailure(undefined);
    try {
      setReviewer(name.trim());
      await api.decide(gateId, approved, notes.trim(), action);
      invalidate("inbox");
      invalidate("campaigns");
      const word = kind === "budget" || kind === "resolve-session" ? `${kind}-${choice}` : choice;
      onDecided(approved, DECISION_WORD[word] ?? (approved ? "aprobado" : "cambios pedidos"));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && onStale) {
        onStale();
        return;
      }
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setSending(null);
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void decide(kind === "task-failed" ? "retry" : "approve");
      }}
      aria-label="Decisión"
    >
      <Field label="Quién revisa" error={errors.name}>
        {(a) => <Input {...a} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />}
      </Field>
      <Field
        label="Notas"
        hint={
          kind === "task-failed"
            ? "Obligatorias al abortar. Al reintentar, el agente las recibe como indicaciones (p. ej. «sin música»). Quedan en el historial."
            : kind === "budget"
              ? "Obligatorias al parar: quedan en el historial."
              : kind === "resolve-session"
                ? "Opcionales: quedan en el historial con la decisión."
                : "Obligatorias al pedir cambios: di qué y dónde (el segundo del vídeo); el estudio lo rehará con ellas."
        }
        error={errors.notes}
      >
        {(a) => <Textarea {...a} value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} />}
      </Field>
      {failure && <ErrorState title="No se pudo enviar la decisión" message={failure} />}
      {kind === "resolve-session" ? (
        <div className="flex flex-wrap gap-3">
          <Button type="submit" disabled={sending !== null}>
            {sending === "approve" ? "Renderizando…" : "Renderizar desde Resolve"}
          </Button>
          <Button variant="secondary" disabled={sending !== null} onClick={() => void decide("skip")}>
            {sending === "skip" ? "Siguiendo…" : "Seguir sin Resolve"}
          </Button>
        </div>
      ) : kind === "task-failed" ? (
        <div className="flex flex-wrap gap-3">
          <Button type="submit" disabled={sending !== null}>
            {sending === "retry" ? "Reintentando…" : "Reintentar la tarea"}
          </Button>
          {canSkip && (
            <Button variant="secondary" disabled={sending !== null} onClick={() => void decide("skip")}>
              {sending === "skip" ? "Saltando…" : "Saltar la tarea"}
            </Button>
          )}
          <Button variant="danger" disabled={sending !== null} onClick={() => void decide("abort")}>
            {sending === "abort" ? "Abortando…" : "Abortar el entregable"}
          </Button>
        </div>
      ) : (
        <div className="flex flex-wrap gap-3">
          <Button type="submit" disabled={sending !== null}>
            {sending === "approve" ? (kind === "budget" ? "Ampliando…" : "Aprobando…") : kind === "budget" ? "Ampliar presupuesto" : "Aprobar"}
          </Button>
          <Button
            variant={kind === "budget" ? "danger" : "secondary"}
            disabled={sending !== null}
            onClick={() => void decide("reject")}
          >
            {sending === "reject"
              ? kind === "budget"
                ? "Parando…"
                : "Enviando…"
              : kind === "budget"
                ? "Parar con notas"
                : "Pedir cambios"}
          </Button>
        </div>
      )}
    </form>
  );
}
