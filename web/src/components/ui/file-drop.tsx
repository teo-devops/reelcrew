"use client";
/*
 * Adaptado de github.com/Augani/openreel-video@b358fabb45ed
 *   apps/web/src/components/onboarding/ai/DropClips.tsx (MIT · Copyright (c) 2024-2026 Augustus Otu and Contributors)
 * Se conservan el arrastre, la deduplicación por nombre+tamaño, la lista de rechazados y la miniatura leída del
 * propio fichero; se quitan el formato de proyecto y los clips de práctica. Textos en español, tokens de theme.css.
 */
import { File as FileIcon, Film, Image as ImageIcon, Music, Upload, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type DragEvent } from "react";
import { cn } from "@/lib/utils";

type MediaKind = "video" | "audio" | "image" | "other";
const KIND_ICON = { video: Film, audio: Music, image: ImageIcon, other: FileIcon } as const;

function kindOf(file: File): MediaKind {
  if (file.type.startsWith("video/")) return "video";
  if (file.type.startsWith("audio/")) return "audio";
  if (file.type.startsWith("image/")) return "image";
  return "other";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatClock(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const m = Math.floor(total / 60);
  return `${m}:${String(total % 60).padStart(2, "0")}`;
}

/** Miniatura, duración y resolución leídas del fichero (sin subirlo). */
function FileThumb({ file }: { file: File }) {
  const kind = kindOf(file);
  const Icon = KIND_ICON[kind];
  const [url, setUrl] = useState<string | null>(null);
  const [meta, setMeta] = useState<string | null>(null);
  useEffect(() => {
    if (kind === "other") return;
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file, kind]);
  const frame = "h-9 w-14 shrink-0 rounded-md bg-surface-muted object-cover";
  return (
    <>
      {kind === "video" && url ? (
        <video
          src={`${url}#t=0.1`}
          preload="metadata"
          muted
          playsInline
          aria-hidden
          className={frame}
          onLoadedMetadata={(e) => {
            const el = e.currentTarget;
            const size = el.videoWidth ? `${el.videoWidth}×${el.videoHeight}` : null;
            setMeta([Number.isFinite(el.duration) ? formatClock(el.duration) : null, size].filter(Boolean).join(" · "));
          }}
        />
      ) : kind === "image" && url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={url}
          alt=""
          className={frame}
          onLoad={(e) => setMeta(`${e.currentTarget.naturalWidth}×${e.currentTarget.naturalHeight}`)}
        />
      ) : (
        <span className="grid h-9 w-14 shrink-0 place-items-center rounded-md bg-surface-muted text-text-muted">
          <Icon className="size-4" aria-hidden />
          {kind === "audio" && url && (
            <audio
              src={url}
              preload="metadata"
              className="hidden"
              onLoadedMetadata={(e) =>
                Number.isFinite(e.currentTarget.duration) && setMeta(formatClock(e.currentTarget.duration))
              }
            />
          )}
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-caption text-text">{file.name}</span>
        <span className="block truncate text-caption text-text-muted">
          {[meta, formatBytes(file.size)].filter(Boolean).join(" · ")}
        </span>
      </span>
    </>
  );
}

/**
 * Zona de arrastrar y soltar (o elegir) ficheros. Controlada: `files` / `onChange`.
 * `accept` filtra por tipo MIME o extensión como el atributo del input; el servidor vuelve a validar el contenido.
 */
export function FileDrop({
  files,
  onChange,
  accept,
  multiple = false,
  maxBytes,
  prompt,
  hint,
  id,
  disabled,
  ...aria
}: {
  files: File[];
  onChange: (files: File[]) => void;
  accept: string;
  multiple?: boolean;
  maxBytes?: number;
  prompt: string;
  hint?: string;
  id?: string;
  disabled?: boolean;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}) {
  const uid = useId();
  const inputId = id ?? uid;
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [rejected, setRejected] = useState<string[]>([]);

  const matches = (f: File) =>
    accept
      .split(",")
      .map((a) => a.trim().toLowerCase())
      .some((a) =>
        a.startsWith(".")
          ? f.name.toLowerCase().endsWith(a)
          : a.endsWith("/*")
            ? f.type.startsWith(a.slice(0, -1))
            : f.type === a,
      );

  const add = (incoming: File[]) => {
    const bad = incoming
      .filter((f) => !matches(f) || (maxBytes !== undefined && f.size > maxBytes))
      .map((f) => (maxBytes !== undefined && f.size > maxBytes ? `${f.name} (más de ${formatBytes(maxBytes)})` : f.name));
    const ok = incoming.filter((f) => matches(f) && (maxBytes === undefined || f.size <= maxBytes));
    setRejected(bad);
    if (!multiple) {
      if (ok[0]) onChange([ok[0]]);
      return;
    }
    const seen = new Set(files.map((f) => `${f.name}:${f.size}`));
    onChange([...files, ...ok.filter((f) => !seen.has(`${f.name}:${f.size}`))]);
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!disabled) add(Array.from(event.dataTransfer.files));
  };

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex flex-col items-center justify-center gap-2 rounded-md border border-dashed border-border bg-surface px-4 py-6 text-center",
          dragging && "border-primary bg-status-running-bg",
          disabled && "opacity-50",
        )}
      >
        <Upload className="size-6 text-text-muted" aria-hidden />
        <label htmlFor={inputId} className={cn("font-medium text-primary", !disabled && "cursor-pointer hover:underline")}>
          {prompt}
        </label>
        {hint && <p className="text-caption text-text-muted">{hint}</p>}
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          accept={accept}
          multiple={multiple}
          disabled={disabled}
          className="sr-only"
          {...aria}
          onChange={(e) => {
            add(Array.from(e.currentTarget.files ?? []));
            e.currentTarget.value = "";
          }}
        />
      </div>
      {rejected.length > 0 && (
        <p role="alert" className="text-caption text-danger">
          No admitido: {rejected.join(", ")}
        </p>
      )}
      {files.length > 0 && (
        <ul className="flex flex-col gap-2">
          {files.map((f, i) => (
            <li key={`${f.name}:${f.size}`} className="flex items-center gap-3 rounded-md border border-border p-2">
              <FileThumb file={f} />
              <button
                type="button"
                disabled={disabled}
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                className="cursor-pointer rounded-md p-1 text-text-muted hover:bg-surface-muted hover:text-text"
              >
                <X className="size-4" aria-hidden />
                <span className="sr-only">Quitar {f.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
