"use client";
import { useId, useState } from "react";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/field";
import type { AssetRef, MockupSpec } from "@/lib/types";

function Layer({ asset, label }: { asset: AssetRef; label: string }) {
  if (!asset.url) return null;
  if (asset.kind === "video")
    return <video src={asset.url} muted loop autoPlay playsInline className="absolute inset-0 size-full object-cover" aria-label={label} />;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={asset.url} alt={label} className="absolute inset-0 size-full object-cover" />;
}

/**
 * Vista previa en un marco de móvil: base, overlay con alfa encima (sin tocar la base) y las zonas que tapa
 * la interfaz de la red (de config/platforms.yaml, vía la API). Es una aproximación visual: el mockup real
 * se exporta con render.master.
 */
export function PhoneMockup({
  spec,
  base,
  overlay,
  emptyText = "Elige una salida como base",
}: {
  spec: MockupSpec;
  base?: AssetRef;
  overlay?: AssetRef;
  /** Lo que se lee en el marco sin base. */
  emptyText?: string;
}) {
  const [zones, setZones] = useState(true);
  const toggleId = useId();
  const pct = (v: number, of: number) => `${(v / of) * 100}%`;
  return (
    <figure className="flex flex-col gap-3">
      <div
        className="relative w-full overflow-hidden rounded-lg border-2 border-text bg-surface-muted"
        // Proporción de la red: dato de la plataforma, no un valor de diseño
        style={{ aspectRatio: `${spec.width} / ${spec.height}` }}
      >
        {base ? (
          <Layer asset={base} label="Base" />
        ) : (
          <p className="absolute inset-0 flex items-center justify-center p-4 text-center text-caption text-text-muted">
            {emptyText}
          </p>
        )}
        {overlay && <Layer asset={overlay} label="Overlay" />}
        {zones &&
          spec.zones.map((z) => (
            <div
              key={z.id}
              title={z.label}
              className="absolute flex items-center justify-center border-2 border-dashed border-danger p-1"
              // Posición y tamaño de cada zona: datos de config/platforms.yaml, en % de la resolución
              style={{ left: pct(z.x, spec.width), top: pct(z.y, spec.height), width: pct(z.w, spec.width), height: pct(z.h, spec.height) }}
            >
              {/* En franjas estrechas (botones laterales) la etiqueta no cabe: queda en el title */}
              {z.w / spec.width >= 0.3 && (
                <span className="rounded-sm bg-danger-surface px-1 text-caption text-danger">{z.label}</span>
              )}
            </div>
          ))}
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-caption text-text-muted">
          {spec.width}×{spec.height} · {spec.aspect}
        </span>
        {spec.zones.length > 0 && (
          <span className="flex items-center gap-2">
            <Checkbox id={toggleId} checked={zones} onCheckedChange={(on) => setZones(on === true)} />
            <Label htmlFor={toggleId} className="text-caption font-normal">
              Zonas que tapa la app
            </Label>
          </span>
        )}
      </figcaption>
    </figure>
  );
}
