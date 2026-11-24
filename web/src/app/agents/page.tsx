"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { RunLog, useAgentRuns } from "@/components/studio/agent-activity";
import { AgentOffice, type OfficeRole, shownState } from "@/components/studio/agent-office";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { AGENT_STATE_LABEL, AGENT_STATE_TONE, roleLabel } from "@/lib/format";
import type { Agent, AgentNow, AgentsState, AgentState, InboxGate } from "@/lib/types";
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

const ALL = "all";
const INBOX_POLL_MS = 10_000;
/** Un agente sin noticias en este tiempo y sin cerrar su ejecución se da por libre (worker reiniciado). */
const STALE_MS = 30 * 60_000;

/** Estado de partida de cada rol a partir de su último evento guardado (GET /agents/state). */
function fromLastEvent(last: AgentsState["roles"][string]): AgentNow {
  const age = Date.now() - new Date(last.at).getTime();
  const state: AgentState =
    last.type === "run_finished" || age > STALE_MS
      ? "idle"
      : last.type === "run_error"
        ? "error"
        : last.type === "run_started"
          ? "working"
          : "typing";
  return { role: last.role, state, tool: last.name, task_id: last.task_id, campaign_id: last.campaign_id,
    deliverable_id: last.deliverable_id, video_id: last.video_id, run_id: last.run_id };
}

function Team({ agents }: { agents: Agent[] }) {
  return (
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
  );
}

/** Columna lateral: el agente elegido, qué hace, su gate si lo tiene y su actividad reciente. */
function AgentPanel({ role, now, runs, gate }: {
  role: string | null;
  now?: OfficeRole;
  runs: ReturnType<typeof useAgentRuns>["runs"];
  gate?: InboxGate;
}) {
  if (!role) {
    return (
      <Section id="agent" title="Agente" description="Elige un personaje de la oficina para ver qué está haciendo.">
        <EmptyState message="Ningún agente seleccionado." />
      </Section>
    );
  }
  const st = shownState(now);
  const mine = runs.filter((r) => r.role === role);
  return (
    <Section id="agent" title={roleLabel(role)} description={<span className="font-mono">{role}</span>}>
      <Card className="flex flex-col gap-4 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={AGENT_STATE_TONE[st] ?? "pending"}>{AGENT_STATE_LABEL[st] ?? st}</StatusBadge>
          {now?.tool && <Tag mono>{now.tool}</Tag>}
        </div>
        {now?.campaign_id && (
          <dl className="grid grid-cols-2 gap-3">
            <div>
              <dt className="text-caption text-text-muted">Campaña</dt>
              <dd>
                <Link href={`/campaigns/${encodeURIComponent(now.campaign_id)}`} className="font-mono text-primary hover:underline">
                  {now.campaign_id}
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-caption text-text-muted">Tarea</dt>
              <dd className="font-mono">{now.task_id || "—"}</dd>
            </div>
          </dl>
        )}
        {gate && (
          <p>
            Tiene un gate pendiente:{" "}
            <Link href={`/gates/${encodeURIComponent(gate.id)}`} className="text-primary hover:underline">
              {gate.title}
            </Link>
          </p>
        )}
        <RunLog runs={mine} showRole={false} empty="Sin actividad reciente." emptyWhen="none" />
      </Card>
    </Section>
  );
}

/** useSearchParams (pestaña por ?tab=) exige un límite de Suspense en una página estática. */
export default function AgentsPage() {
  return (
    <Suspense fallback={<AppShell><LoadingState rows={6} /></AppShell>}>
      <AgentsView />
    </Suspense>
  );
}

function AgentsView() {
  const search = useSearchParams();
  const { data, error, loading, retry } = useApi(api.agents, [], { key: "agents", refetchOnFocus: false });
  const agents = [...(data ?? [])].sort((a, b) => rank(a.name) - rank(b.name));
  const roles = useMemo(() => agents.map((a) => a.name), [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const [campaign, setCampaign] = useState(ALL);
  const scope = campaign === ALL ? "" : campaign;
  const campaigns = useApi(api.campaigns, [], { key: "campaigns", refetchOnFocus: false });
  const initial = useApi(() => api.agentsState(scope), [scope], { key: `agents:state:${scope}`, refetchOnFocus: false });
  const inbox = useApi(() => api.inbox("pending"), [], { key: "inbox:pending", pollMs: INBOX_POLL_MS });
  const [live, setLive] = useState<Record<string, AgentNow>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const { runs, connected } = useAgentRuns(api.activityAllUrl(scope), {
    maxRuns: 60,
    onActivity: (a) => setLive((prev) => ({ ...prev, [a.role]: a })),
  });

  const gates = (inbox.data ?? []).filter((g) => g.role && (!scope || g.campaign_id === scope));
  const now: Record<string, OfficeRole> = {};
  for (const [role, last] of Object.entries(initial.data?.roles ?? {})) now[role] = fromLastEvent(last);
  for (const [role, a] of Object.entries(live)) if (!scope || a.campaign_id === scope) now[role] = a;
  for (const g of gates) now[g.role] = { ...now[g.role], role: g.role, waitingHuman: true, gate_id: g.id };

  return (
    <AppShell
      aside={
        <AgentPanel role={selected} now={selected ? now[selected] : undefined} runs={runs}
          gate={gates.find((g) => g.role === selected)} />
      }
    >
      <PageHeader
        eyebrow="Sistema"
        title="Agentes"
        description="El equipo trabajando: un personaje por rol en la oficina, en vivo, y en Equipo sus skills, dónde corre y qué puede tocar (MCP). Los roles se definen en .claude/agents y config/routing.yaml."
      />
      {loading && !data ? (
        <LoadingState rows={6} />
      ) : error ? (
        <ErrorState title="No se pudo cargar el equipo" message={error.message} onRetry={retry} />
      ) : agents.length === 0 ? (
        <EmptyState message="No hay roles en .claude/agents." />
      ) : (
        <Tabs defaultValue={search.get("tab") ?? "oficina"}>
          <TabsList aria-label="Vistas del equipo">
            <TabsTrigger value="oficina">Oficina</TabsTrigger>
            <TabsTrigger value="equipo">Equipo</TabsTrigger>
          </TabsList>
          <TabsContent value="oficina">
            <div className="flex flex-col gap-4">
              <div className="flex flex-wrap items-end justify-between gap-4">
                <Field label="Campaña" className="w-72">
                  {(a) => (
                    <Select
                      {...a}
                      value={campaign}
                      onValueChange={(v) => {
                        setCampaign(v);
                        setLive({});
                      }}
                      options={[
                        { value: ALL, label: "Todas las campañas" },
                        ...(campaigns.data ?? []).map((c) => ({ value: c.campaign_id, label: c.title || c.campaign_id })),
                      ]}
                    />
                  )}
                </Field>
                {connected === false && <span className="text-caption text-text-muted">Reconectando…</span>}
              </div>
              {campaigns.error && (
                <ErrorState title="No se pudieron listar las campañas" message={campaigns.error.message} onRetry={campaigns.retry} />
              )}
              {initial.error && (
                <ErrorState title="No se pudo leer qué hace cada agente" message={initial.error.message} onRetry={initial.retry} />
              )}
              {initial.data && !roles.some((r) => shownState(now[r]) !== "idle") && (
                <EmptyState message="Nadie trabaja ahora: los agentes pasean por la oficina hasta que una campaña les dé trabajo." />
              )}
              <AgentOffice roles={roles} now={now} selected={selected} onSelect={setSelected} />
            </div>
          </TabsContent>
          <TabsContent value="equipo">
            <Team agents={agents} />
          </TabsContent>
        </Tabs>
      )}
    </AppShell>
  );
}
