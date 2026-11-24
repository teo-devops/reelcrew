"use client";
import { Download } from "lucide-react";
import { AudioPlayer } from "@/components/studio/audio-player";
import { LayerBadge } from "@/components/studio/layer-badge";
import type { AssetRef } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Ruta lakeFS de un fichero (rama/ruta), como se cita en toda la web. */
export function AssetPath({ asset, className }: { asset: AssetRef; className?: string }) {
  return (
    <span className={cn("font-mono text-caption break-all text-text-muted", className)}>
      {asset.branch ? `${asset.branch}/` : ""}
      {asset.path}
    </span>
  );
}

/**
 * Vista previa de un fichero del lago: vídeo, imagen o audio con su reproductor; el resto, enlace de descarga.
 * Sin `url` (lakeFS no disponible) se muestra solo la ruta.
 */
export function MediaPreview({
  asset,
  showPath = true,
  showLayer = false,
  className,
}: {
  asset: AssetRef;
  showPath?: boolean;
  showLayer?: boolean;
  className?: string;
}) {
  const name = asset.path.split("/").pop() ?? asset.path;
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {(showPath || showLayer) && (
        <div className="flex flex-wrap items-center gap-2">
          {showLayer && <LayerBadge layer={asset.layer} />}
          {showPath && <AssetPath asset={asset} />}
        </div>
      )}
      {asset.url && asset.kind === "video" && (
        <video controls preload="metadata" src={asset.url} className="max-h-96 w-auto rounded-md border border-border" />
      )}
      {asset.url && asset.kind === "image" && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={asset.url} alt={`Vista previa de ${asset.path}`} className="max-h-96 w-auto rounded-md border border-border" />
      )}
      {asset.url && asset.kind === "audio" && <AudioPlayer src={asset.url} label={name} />}
      {asset.url && !["video", "image", "audio"].includes(asset.kind) && (
        <a
          href={asset.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex w-fit items-center gap-2 text-caption text-primary hover:underline"
        >
          <Download className="size-4" aria-hidden />
          Abrir {name}
        </a>
      )}
    </div>
  );
}
