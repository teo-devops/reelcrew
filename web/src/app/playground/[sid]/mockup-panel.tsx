"use client";
import { Film, X } from "lucide-react";
import { useState } from "react";
import { JobChip } from "@/components/studio/job-chip";
import { AssetPath, MediaPreview } from "@/components/studio/media-preview";
import { Section } from "@/components/studio/page-header";
import { PhoneMockup } from "@/components/studio/phone-mockup";
import { ErrorState, LoadingState } from "@/components/studio/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import { platformLabel } from "@/lib/format";
import type { AssetRef, PlaygroundSession } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";

function Slot({ label, asset, onClear }: { label: string; asset?: AssetRef; onClear: () => void }) {
  return (
    <div className="flex items-start justify-between gap-2">
      <div className="flex min-w-0 flex-col gap-1">
        <span className="text-caption text-text-muted">{label}</span>
        {asset ? <AssetPath asset={asset} /> : <span className="text-caption text-text-muted">— (usa «{label}» en una variante)</span>}
      </div>
      {asset && (
        <Button variant="ghost" size="sm" onClick={onClear} aria-label={`Quitar ${label.toLowerCase()}`}>
          <X className="size-4" aria-hidden />
        </Button>
      )}
    </div>
  );
}

/** Columna lateral: marco de la red con la base y el overlay elegidos, y exportación real del mockup. */
export function MockupPanel({
  session,
  base,
  overlay,
  onClearBase,
  onClearOverlay,
}: {
  session: PlaygroundSession;
  base?: AssetRef;
  overlay?: AssetRef;
  onClearBase: () => void;
  onClearOverlay: () => void;
}) {
  const platforms = useApi(api.platforms, [], { key: "platforms", refetchOnFocus: false });
  const [chosen, setChosen] = useState<string>();
  const platform = chosen ?? platforms.data?.[0]?.id;
  const spec = useApi(() => (platform ? api.mockupSpec(platform) : Promise.resolve(null)), [platform], {
    key: platform ? `mockup:${platform}` : undefined,
    refetchOnFocus: false,
  });
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();

  const exportMockup = async () => {
    if (!platform || !base) return;
    setBusy(true);
    setFailure(undefined);
    try {
      await api.exportMockup(session.sid, { platform, base_path: base.path, overlay_path: overlay?.path ?? "" });
      invalidate(`playground:${session.sid}`);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-8 xl:sticky xl:top-8">
      <Section id="mockup" title="Mockup" description="Así se vería en la red, con las zonas que tapa su interfaz.">
        <Card className="flex flex-col gap-4 p-4">
        {platforms.error && !platforms.data ? (
          <ErrorState title="No se pudieron leer las plataformas" message={platforms.error.message} onRetry={platforms.retry} />
        ) : (
          <Field label="Plataforma">
            {(a) => (
              <Select
                {...a}
                value={platform ?? ""}
                onValueChange={setChosen}
                placeholder="Cargando…"
                options={(platforms.data ?? []).map((p) => ({ value: p.id, label: `${platformLabel(p.id)} · ${p.aspect}` }))}
              />
            )}
          </Field>
        )}
        {spec.loading && !spec.data ? (
          <LoadingState rows={4} />
        ) : spec.error ? (
          <ErrorState title="No se pudo leer el marco de la plataforma" message={spec.error.message} onRetry={spec.retry} />
        ) : spec.data ? (
          <PhoneMockup spec={spec.data} base={base} overlay={overlay} />
        ) : null}
        <Slot label="Base" asset={base} onClear={onClearBase} />
        <Slot label="Overlay" asset={overlay} onClear={onClearOverlay} />
        {failure && <ErrorState title="No se pudo exportar el mockup" message={failure} />}
        <div>
          <Button variant="secondary" onClick={() => void exportMockup()} disabled={!base || !platform || busy}>
            <Film className="size-4" aria-hidden />
            {busy ? "Exportando…" : "Exportar mockup"}
          </Button>
        </div>
        </Card>
      </Section>

      {session.mockups.length > 0 && (
        <Section id="mockups" title="Mockups exportados" description="Composición real con render.master (base intacta + overlay).">
          <ul className="flex flex-col gap-4">
            {[...session.mockups].reverse().map((m) => (
              <li key={m.mockup_id}>
                <Card className="flex flex-col gap-2 p-3">
                <span className="text-caption text-text-muted">{platformLabel(m.platform)}</span>
                {m.job_view?.status === "COMPLETED" && m.job_view.result?.outputs.length ? (
                  m.job_view.result.outputs.map((o) => <MediaPreview key={o.path} asset={o} />)
                ) : (
                  <>
                    {m.job && <JobChip jobId={m.job} onDone={() => invalidate(`playground:${session.sid}`)} />}
                    {m.job_view?.error && <p className="text-caption text-danger">{m.job_view.error}</p>}
                  </>
                )}
                </Card>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
