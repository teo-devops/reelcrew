"use client";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { api, ApiError, reviewer, setReviewer } from "@/lib/api";
import { invalidate } from "@/lib/use-api";
import { ErrorState } from "./states";

/**
 * Decisión de un gate: aprobar, o rechazar con notas (obligatorias: son el feedback del agente).
 * Quien revisa se identifica por nombre hasta que haya SSO.
 */
export function GateDecision({
  gateId,
  onDecided,
  onStale,
}: {
  gateId: string;
  onDecided: (approved: boolean) => void;
  /** El gate ya no está pendiente (lo resolvió otra persona o Kitsu): recargar. */
  onStale?: () => void;
}) {
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<{ name?: string; notes?: string }>({});
  const [sending, setSending] = useState<null | "approve" | "reject">(null);
  const [failure, setFailure] = useState<string>();

  useEffect(() => setName(reviewer()), []);

  async function decide(approved: boolean) {
    const errs: typeof errors = {};
    if (!name.trim()) errs.name = "Indica quién revisa";
    if (!approved && !notes.trim()) errs.notes = "Para rechazar hacen falta notas: son el feedback que recibe el agente";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setSending(approved ? "approve" : "reject");
    setFailure(undefined);
    try {
      setReviewer(name.trim());
      await api.decide(gateId, approved, notes.trim());
      invalidate("inbox");
      invalidate("campaigns");
      onDecided(approved);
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
        void decide(true);
      }}
      aria-label="Decisión"
    >
      <Field label="Quién revisa" error={errors.name}>
        {(a) => <Input {...a} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />}
      </Field>
      <Field
        label="Notas"
        hint="Obligatorias al rechazar: el agente rehará el trabajo con ellas."
        error={errors.notes}
      >
        {(a) => <Textarea {...a} value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} />}
      </Field>
      {failure && <ErrorState title="No se pudo enviar la decisión" message={failure} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={sending !== null}>
          {sending === "approve" ? "Aprobando…" : "Aprobar"}
        </Button>
        <Button variant="danger" disabled={sending !== null} onClick={() => void decide(false)}>
          {sending === "reject" ? "Rechazando…" : "Rechazar con notas"}
        </Button>
      </div>
    </form>
  );
}
