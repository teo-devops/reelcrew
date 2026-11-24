"use client";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { roleLabel } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const QUEUE_LABEL: Record<string, string> = {
  "studio-agents": "Clúster",
  "studio-media": "Clúster (media)",
  "resolve-edge": "Workstation con NLE",
};

/** Orden del flujo de producción: así se lee el equipo de arriba abajo. */
const ORDER = [
  "creative-director",
  "producer",
  "data-wrangler",
  "story-editor",
  "genai-artist",
  "voice-artist",
  "motion-designer",
  "colorist",
  "sound-designer",
  "finishing-editor",
  "qa-supervisor",
  "social-strategist",
];
const rank = (n: string) => (ORDER.indexOf(n) === -1 ? ORDER.length : ORDER.indexOf(n));

function List({ label, items, mono }: { label: string; items: string[]; mono?: boolean }) {
  if (!items.length) return null;
  return (
    <div className="flex flex-col gap-1">
      <span className="text-caption text-text-muted">{label}</span>
      <ul className="flex flex-wrap gap-1">
        {items.map((i) => (
          <li key={i}>
            <Tag mono={mono}>{i}</Tag>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function AgentsPage() {
  const { data, error, loading, retry } = useApi(api.agents, [], { key: "agents", refetchOnFocus: false });
  const agents = [...(data ?? [])].sort((a, b) => rank(a.name) - rank(b.name));

  return (
    <AppShell>
      <PageHeader
        eyebrow="Sistema"
        title="Agentes"
        description="El equipo: un rol por agente, con sus skills de oficio, dónde corre y qué puede tocar (MCP). Se definen en .claude/agents y config/routing.yaml."
      />
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error ? (
        <ErrorState title="No se pudo cargar el equipo" message={error.message} onRetry={retry} />
      ) : agents.length === 0 ? (
        <EmptyState message="No hay roles en .claude/agents." />
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {agents.map((a) => (
            <li key={a.name}>
              <Card className="flex h-full flex-col gap-3 p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-col gap-1">
                    <h2 className="text-lead font-medium">{roleLabel(a.name)}</h2>
                    <p className="font-mono text-caption text-text-muted">{a.name}</p>
                  </div>
                  {a.queue && <Tag>{QUEUE_LABEL[a.queue] ?? a.queue}</Tag>}
                </div>
                <p className="text-text-muted">{a.description}</p>
                <div className="flex flex-col gap-3">
                  <List label="Skills" items={a.skills} mono />
                  <List label="MCP" items={a.mcp} mono />
                  <List
                    label="Proveedor preferido"
                    items={Object.entries(a.providers).map(([cap, p]) => `${cap} → ${p}`)}
                    mono
                  />
                </div>
                {a.model && <p className="text-caption text-text-muted">Modelo: {a.model}</p>}
              </Card>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
