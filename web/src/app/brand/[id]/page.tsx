"use client";
import { FileCode2, FileJson } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { Tag } from "@/components/studio/layer-badge";
import { PageHeader, Section } from "@/components/studio/page-header";
import { EmptyState, ErrorState, LoadingState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError } from "@/lib/api";
import type { BrandKitDetail } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { BrandEditor, REQUIRED_COLORS } from "../brand-editor";

function Overview({ kit }: { kit: BrandKitDetail }) {
  const roles = [...REQUIRED_COLORS.map(([r]) => r), ...Object.keys(kit.colors).filter((r) => !REQUIRED_COLORS.some(([x]) => x === r))];
  return (
    <>
      {/* brand.css del kit: variables --brand-* y @font-face con URLs firmadas, para ver las tipografías reales */}
      {/* eslint-disable-next-line @next/next/no-css-tags */}
      <link rel="stylesheet" href={api.brandCssUrl(kit.id, kit.version)} />
      <Section id="palette" title="Paleta">
        <Card>
          {/* Las muestras son el dato (colores del kit), no estilo de la web */}
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {roles.map((r) => (
              <li key={r} className="flex flex-col gap-2">
                <span aria-hidden className="h-14 rounded-md border border-border" style={{ background: kit.colors[r] }} />
                <span className="flex flex-col">
                  <span className="text-caption font-medium">{r}</span>
                  <span className="font-mono text-caption text-text-muted">{kit.colors[r]}</span>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      </Section>

      <Section id="specimen" title="Tipografía sobre la marca" description="Así se ven texto y acentos sobre los fondos del kit (con las tipografías del kit si están publicadas).">
        {/* Vista previa con los valores del kit: es el dato que se revisa */}
        <div className="flex flex-col gap-3 rounded-lg p-6" style={{ background: kit.colors.ink, color: kit.colors.text }}>
          <p style={{ fontFamily: `"${kit.fonts.display}", sans-serif`, fontSize: 40, lineHeight: 1.1 }}>{kit.name}</p>
          <p style={{ fontFamily: `"${kit.fonts.heading}", sans-serif`, fontSize: 22, color: kit.colors.accent_tech }}>
            Título con el acento principal
          </p>
          <div className="rounded-md p-4" style={{ background: kit.colors.card }}>
            <p style={{ fontFamily: `"${kit.fonts.body}", sans-serif`, fontSize: 16 }}>
              Texto de cuerpo sobre la tarjeta. <span style={{ color: kit.colors.accent_local }}>Expresión local destacada.</span>{" "}
              <span style={{ color: kit.colors.muted }}>Texto secundario.</span>
            </p>
            <p style={{ fontFamily: `"${kit.fonts.mono}", monospace`, fontSize: 14, color: kit.colors.ok }}>✓ 1.234 · 98 %</p>
          </div>
        </div>
      </Section>

      <Section id="contrast" title="Contraste" description="WCAG 2.1 medido sobre las parejas que dibuja el grafismo.">
        {kit.checks.warnings.length === 0 ? (
          <Card className="text-status-done-fg">Todas las parejas son legibles y ok/error se distinguen con daltonismo.</Card>
        ) : (
          <Card className="flex flex-col gap-2">
            {kit.checks.warnings.map((w) => (
              <p key={w} className="text-caption text-status-awaiting-fg">
                ! {w}
              </p>
            ))}
          </Card>
        )}
      </Section>

      <Section id="logos" title="Logos">
        {kit.logo_files.length === 0 ? (
          <EmptyState message="Este kit no tiene logos publicados." />
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {kit.logo_files.map((lg) => (
              <li key={lg.file}>
                <Card className="flex flex-col gap-2 p-3">
                  {lg.asset.url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={lg.asset.url} alt={`Logo ${lg.variant}`} className="h-20 w-full object-contain" />
                  ) : (
                    <span className="font-mono text-caption">{lg.file}</span>
                  )}
                  <span className="text-caption text-text-muted">{lg.variant}</span>
                </Card>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section id="export" title="Exportar" description="Formatos estándar para otras herramientas y para las plantillas HTML.">
        <div className="flex flex-wrap gap-3">
          <Button variant="secondary" asChild>
            <a href={api.brandTokensUrl(kit.id, kit.version)} download>
              <FileJson className="size-4" aria-hidden />
              W3C Design Tokens (.json)
            </a>
          </Button>
          <Button variant="secondary" asChild>
            <a href={api.brandCssUrl(kit.id, kit.version)} target="_blank" rel="noreferrer">
              <FileCode2 className="size-4" aria-hidden />
              brand.css
            </a>
          </Button>
        </div>
      </Section>
    </>
  );
}

export default function BrandKitPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [version, setVersion] = useState<number>();
  const [tab, setTab] = useState("resumen");
  const { data, error, loading, retry } = useApi(() => api.brandKit(id, version), [id, version], {
    key: `brand-kits:${id}:${version ?? "last"}`,
  });

  return (
    <AppShell>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/brand" className="hover:text-text">
          Marca
        </Link>{" "}
        / <span className="font-mono">{id}</span>
      </nav>
      {loading && !data ? (
        <LoadingState rows={4} />
      ) : error && !data ? (
        error instanceof ApiError && error.status === 404 ? (
          <ErrorState title="Kit no encontrado" message={`No hay ningún brand kit con id ${id}.`} />
        ) : (
          <ErrorState title="No se pudo cargar el kit" message={error.message} onRetry={retry} />
        )
      ) : data ? (
        <>
          <PageHeader
            eyebrow="Biblioteca"
            title={data.name}
            description={data.description || undefined}
            actions={
              <>
                {data.version === 0 ? <Tag>Semilla de config/brand</Tag> : <StatusBadge status="done">Publicado</StatusBadge>}
                {data.versions.length > 0 && (
                  <div className="w-36">
                    <Select
                      aria-label="Versión"
                      value={String(version ?? data.version)}
                      onValueChange={(v) => setVersion(Number(v))}
                      options={[...data.versions].reverse().map((v) => ({ value: String(v), label: `v${v}` }))}
                    />
                  </div>
                )}
              </>
            }
          >
            <p className="font-mono text-caption text-text-muted">
              {data.id} · {data.version ? `v${data.version}` : "sin publicar"} · origen {data.source.type}
              {data.source.url ? ` (${data.source.url})` : ""}
              {data.source.by ? ` · ${data.source.by}` : ""}
            </p>
          </PageHeader>
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList aria-label="Secciones del kit">
              <TabsTrigger value="resumen">Resumen</TabsTrigger>
              <TabsTrigger value="editar">Editar</TabsTrigger>
            </TabsList>
            <TabsContent value="resumen">
              <Overview kit={data} />
            </TabsContent>
            <TabsContent value="editar">
              <BrandEditor
                key={`${data.id}-${data.version}`}
                mode="edit"
                initial={{
                  ...data,
                  logo_urls: Object.fromEntries(data.logo_files.filter((l) => l.asset.url).map((l) => [l.file, l.asset.url as string])),
                }}
                onPublished={(_, v) => {
                  setVersion(v);
                  setTab("resumen");
                  retry();
                }}
              />
            </TabsContent>
          </Tabs>
        </>
      ) : null}
    </AppShell>
  );
}
