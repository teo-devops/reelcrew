"use client";
import { useEffect, useState } from "react";
import { Field, Input } from "@/components/ui/field";
import { reviewer, setReviewer } from "@/lib/api";

/** Nombre de quien hace un cambio (hasta que haya SSO): se recuerda en este navegador y va en el historial. */
export function useWho() {
  const [name, setName] = useState("");
  useEffect(() => setName(reviewer()), []);
  const commit = () => {
    const n = name.trim();
    if (n) setReviewer(n);
    return n;
  };
  return { name, setName, commit };
}

export function WhoField({
  who,
  error,
  label = "Tu nombre",
}: {
  who: ReturnType<typeof useWho>;
  error?: string;
  label?: string;
}) {
  return (
    <Field label={label} hint="Queda en el historial del lago junto al cambio." error={error}>
      {(a) => <Input {...a} value={who.name} onChange={(e) => who.setName(e.target.value)} autoComplete="name" />}
    </Field>
  );
}
