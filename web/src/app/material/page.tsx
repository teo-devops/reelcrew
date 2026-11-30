"use client";
import { FileAudio, FileImage, FileQuestion, FileVideo } from "lucide-react";
import { useMemo, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { FilterTabs } from "@/components/studio/filter-tabs";
import { LayerBadge } from "@/components/studio/layer-badge";
import { PageHeader } from "@/components/studio/page-header";
import { UploadMaterialDialog } from "@/components/studio/upload-material-dialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";

type Layer = "bronze" | "silver" | "gold";
type Kind = "any" | "video" | "audio" | "image" | "other";

const LAYER_HELP: Record<Layer, string> = {
  bronze: "Material original, inmutable, tal como se ingestó (main).",
  silver: "Espacio de trabajo enriquecido: proxies, transcripciones, generaciones. Vive en la rama de cada campaña.",
  gold: "Entregables aprobados por QA y por una persona (main).",
};
const KIND_ICON = { video: FileVideo, audio: FileAudio, image: FileImage, other: FileQuestion } as const;
const LIMIT = 200; // el límite por defecto de GET /assets

export default function MediaPage() {
  const [layer, setLayer] = useState<Layer>("bronze");
  const [campaign, setCampaign] = useState("");
  const [applied, setApplied] = useState("");
  const [kind, setKind] = useState<Kind>("any");
  const [q, setQ] = useState("");
  const campaigns = useApi(api.campaigns, [], { key: "campaigns" });
  const services = useApi(api.services, [], { key: "services", refetchOnFocus: false });

  const branch = layer === "silver" && applied ? `campaign-${applied}` : "";
  const needsBranch = layer === "silver" && !applied;
  const assets = useApi(
    () => (needsBranch ? Promise.resolve([]) : api.assets(`${layer}/`, branch)),
    [layer, branch, needsBranch],
    { key: `assets:${layer}:${branch}`, refetchOnFocus: false },
  );

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (assets.data ?? [])
      .filter((a) => kind === "any" || a.kind === kind)
      .filter((a) => !needle || a.path.toLowerCase().includes(needle));
  }, [assets.data, kind, q]);
  const storage = services.data?.storage;
  // La misma capa y rama en la interfaz de lakeFS (historial, commits, descargas)
  const lakefsHere =
    storage && !needsBranch
      ? `${storage.lakefs_url}/objects?ref=${encodeURIComponent(branch || storage.main_branch)}&path=${encodeURIComponent(`${layer}/`)}`
      : "";
  const count = (k: Kind) => (assets.data ?? []).filter((a) => k === "any" || a.kind === k).length;

  return (
    <AppShell>
      <PageHeader
        eyebrow="Biblioteca"
        title="Material"
        description="El lago de media por capas. Se cita siempre por ruta de lakeFS. Sube aquí el material original (vídeos, fotos, audio): entra en bronze."
        actions={<UploadMaterialDialog />}
      />
      <div className="flex flex-col gap-3">
        <FilterTabs
          label="Capa del lago"
          value={layer}
          onChange={(v) => setLayer(v)}
          options={[
            { value: "bronze", label: "Bronze" },
            { value: "silver", label: "Silver" },
            { value: "gold", label: "Gold" },
          ]}
        />
        <p className="flex items-center gap-2 text-caption text-text-muted">
          <LayerBadge layer={layer} />
          {LAYER_HELP[layer]}
          {lakefsHere && (
            <a href={lakefsHere} target="_blank" rel="noreferrer" className="text-primary hover:underline">
              Ver en lakeFS
              <span className="sr-only"> (se abre en otra pestaña)</span>
            </a>
          )}
        </p>
      </div>

      {layer === "silver" && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            setApplied(campaign.trim().replace(/^campaign-/, ""));
          }}
        >
          <Field label="Campaña" hint="Silver se lee en la rama campaign-<id> de lakeFS." className="w-80 max-w-full">
            {(a) => (
              <>
                <Input {...a} list="campaign-ids" value={campaign} onChange={(e) => setCampaign(e.target.value)} placeholder="cmp-…" />
                <datalist id="campaign-ids">
                  {(campaigns.data ?? []).map((c) => (
                    <option key={c.campaign_id} value={c.campaign_id}>
                      {c.title}
                    </option>
                  ))}
                </datalist>
              </>
            )}
          </Field>
          <Button type="submit" variant="secondary" disabled={!campaign.trim()}>
            Ver rama
          </Button>
        </form>
      )}

      {needsBranch ? (
        <EmptyState message="Elige una campaña para ver su espacio de trabajo en silver." />
      ) : assets.loading && !assets.data ? (
        <LoadingState rows={6} />
      ) : assets.error ? (
        <ErrorState title="No se pudo listar el lago" message={assets.error.message} onRetry={assets.retry} />
      ) : !assets.data?.length ? (
        <EmptyState message={`No hay ficheros en ${layer}${branch ? ` (${branch})` : ""}.`} />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <FilterTabs
              label="Tipo de fichero"
              value={kind}
              onChange={setKind}
              options={[
                { value: "any", label: "Todo", count: count("any") },
                { value: "video", label: "Vídeo", count: count("video") },
                { value: "audio", label: "Audio", count: count("audio") },
                { value: "image", label: "Imagen", count: count("image") },
                { value: "other", label: "Otros", count: count("other") },
              ]}
            />
            <Input
              type="search"
              aria-label="Filtrar por ruta"
              placeholder="Filtrar por ruta…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="w-64 max-w-full"
            />
          </div>
          {assets.data.length >= LIMIT && (
            <p className="text-caption text-text-muted">Se muestran los primeros {LIMIT} ficheros.</p>
          )}
          {rows.length === 0 ? (
            <EmptyState message="Ningún fichero coincide con el filtro." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Ruta</TableHead>
                  <TableHead>Tipo</TableHead>
                  <TableHead>Rama</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((a) => {
                  const Icon = KIND_ICON[a.kind as keyof typeof KIND_ICON] ?? FileQuestion;
                  return (
                    <TableRow key={a.path}>
                      <TableCell className="font-mono text-caption break-all">{a.path}</TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-2 text-text-muted">
                          <Icon className="size-4" aria-hidden />
                          {a.kind}
                        </span>
                      </TableCell>
                      <TableCell className="font-mono text-caption text-text-muted">{a.branch}</TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </div>
      )}
    </AppShell>
  );
}
