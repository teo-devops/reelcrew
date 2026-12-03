import type { MockupSpec } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * Lienzo 9:16 en miniatura: el formato del vídeo como protagonista aunque aún no haya imagen. Muestra la
 * imagen o el vídeo si lo hay; si no, un lienzo negro con la luz de tally cuando el estudio está trabajando y el
 * timecode en monoespaciada. Con `spec` (GET /platforms/{red}/mockup) dibuja las zonas que tapa la interfaz de
 * la red y el formato, para que el lienzo vacío ya diga dónde no poner nada importante.
 */
export function Slate({
  src,
  kind,
  live,
  timecode,
  spec,
  label,
  className,
}: {
  src?: string;
  kind?: "image" | "video";
  live?: boolean;
  timecode?: string;
  spec?: MockupSpec;
  /** Sin etiqueta, el lienzo es decorativo (lo nombra quien lo contiene, p. ej. el botón de la miniatura). */
  label?: string;
  className?: string;
}) {
  return (
    <div
      role={label ? "img" : undefined}
      aria-label={label || undefined}
      aria-hidden={label ? undefined : true}
      className={cn("relative aspect-[9/16] w-full overflow-hidden rounded-lg border border-border bg-media", className)}
    >
      {src && kind === "video" && (
        // Vista previa muda y sin controles: el detalle se ve en la página del vídeo
        <video src={`${src}#t=0.5`} muted playsInline preload="metadata" className="absolute inset-0 size-full object-cover" />
      )}
      {src && kind !== "video" && (
        // eslint-disable-next-line @next/next/no-img-element -- URL firmada del lago, sin optimizador de Next
        <img src={src} alt="" className="absolute inset-0 size-full object-cover" />
      )}
      {spec &&
        spec.zones.map((z) => (
          <span
            key={z.id}
            aria-hidden
            className="absolute border border-dashed border-safe-zone-line bg-safe-zone"
            style={{
              left: `${(z.x / spec.width) * 100}%`,
              top: `${(z.y / spec.height) * 100}%`,
              width: `${(z.w / spec.width) * 100}%`,
              height: `${(z.h / spec.height) * 100}%`,
            }}
          />
        ))}
      {spec && (
        <span className="absolute inset-x-0 top-1/2 -translate-y-1/2 text-center font-mono text-caption text-on-media">
          {spec.aspect} · {spec.width}×{spec.height}
        </span>
      )}
      {live && (
        <span aria-hidden className="absolute top-2 left-2 size-2 animate-pulse rounded-full bg-primary" />
      )}
      {timecode && (
        <span className="absolute right-2 bottom-2 rounded-sm bg-scrim px-1 font-mono text-caption text-on-scrim">
          {timecode}
        </span>
      )}
    </div>
  );
}
