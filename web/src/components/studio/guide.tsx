"use client";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useId } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Guía de un paso: qué decides aquí y qué pasará después. Va junto a lo que la persona está haciendo (no en una
 * página de ayuda aparte) y en frases cortas.
 */
export function Guide({
  decide,
  next,
  className,
}: {
  decide: React.ReactNode;
  next?: React.ReactNode;
  className?: string;
}) {
  return (
    <aside aria-label="Guía de este paso" className={cn("flex flex-col gap-3 border-l-2 border-primary pl-4", className)}>
      <div className="flex flex-col gap-1">
        <p className="text-caption font-semibold uppercase tracking-wide text-text-muted">Qué decides aquí</p>
        <div className="text-body text-text">{decide}</div>
      </div>
      {next && (
        <div className="flex flex-col gap-1">
          <p className="text-caption font-semibold uppercase tracking-wide text-text-muted">Qué pasa después</p>
          <div className="text-body text-text-muted">{next}</div>
        </div>
      )}
    </aside>
  );
}

/**
 * Banda «siguiente paso»: lo que la persona tiene que hacer ahora, con el enlace directo. `tone="waiting"` cuando
 * el estudio espera a la persona; `info` cuando solo informa de lo que está pasando.
 */
export function NextStep({
  title,
  children,
  href,
  action,
  tone = "waiting",
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
  href?: string;
  action?: string;
  tone?: "waiting" | "info";
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn(
        "flex flex-col gap-3 rounded-lg border p-4 sm:flex-row sm:items-center sm:justify-between",
        tone === "waiting" ? "border-status-awaiting-fg bg-status-awaiting-bg" : "border-border bg-surface",
      )}
    >
      <div className="flex min-w-0 flex-col gap-1">
        <h2 id={id} className={cn("text-lead font-medium", tone === "waiting" ? "text-status-awaiting-fg" : "text-text")}>
          {title}
        </h2>
        {children && <div className="text-body text-text">{children}</div>}
      </div>
      {href && action && (
        <Button asChild className="shrink-0">
          <Link href={href}>
            {action}
            <ArrowRight aria-hidden className="size-4" />
          </Link>
        </Button>
      )}
    </section>
  );
}
