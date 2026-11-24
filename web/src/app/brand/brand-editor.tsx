"use client";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Section } from "@/components/studio/page-header";
import { ErrorState } from "@/components/studio/states";
import { StatusBadge } from "@/components/studio/status-badge";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FileDrop } from "@/components/ui/file-drop";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { BrandChecks, BrandImport, BrandKitDetail, FontFile } from "@/lib/types";
import { invalidate, useApi } from "@/lib/use-api";
import { ColorPicker } from "@/vendor/openreel/color-picker";

export const REQUIRED_COLORS: [string, string][] = [
  ["accent_tech", "Acento principal: conceptos, bordes activos"],
  ["accent_local", "Acento secundario: expresiones, CTA, avisos"],
  ["text", "Texto sobre fondo oscuro"],
  ["muted", "Texto secundario"],
  ["ink", "Fondo de tarjetas"],
  ["card", "Superficie de tarjetas"],
  ["ok", "Solo estados correctos"],
  ["error", "Solo errores o bloqueos"],
];
const FONT_ROLES: [string, string][] = [
  ["display", "Titulares grandes"],
  ["heading", "Títulos"],
  ["body", "Texto"],
  ["mono", "Código y cifras"],
];
const LOGO_VARIANTS = ["primary", "mono", "icon", "on-dark", "on-light"].map((v) => ({ value: v, label: v }));
const MB = 1024 * 1024;

/** Mismo saneado que el servidor (api/uploads.safe_name): el kit referencia el nombre final del fichero. */
const safeName = (n: string) => n.split(/[\\/]/).pop()!.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^[.-]+|[.-]+$/g, "").slice(0, 80);

export interface EditorInitial {
  id?: string;
  name?: string;
  description?: string;
  colors?: Record<string, string>;
  fonts?: Record<string, string>;
  font_files?: FontFile[];
  logos?: { variant: string; file: string }[];
  logo_urls?: Record<string, string>;
  motion?: Record<string, number>;
  overlay?: Record<string, unknown>;
  audio?: Record<string, unknown>;
  generation?: Record<string, string>;
  consistency_anchors?: string[];
  source?: BrandKitDetail["source"];
}

export function initialFromImport(imp: BrandImport): EditorInitial {
  return {
    name: (imp.kit.name as string) || imp.suggested_name || "",
    description: (imp.kit.description as string) || "",
    colors: imp.kit.colors,
    fonts: imp.kit.fonts,
    motion: imp.kit.motion as Record<string, number>,
    overlay: imp.kit.overlay,
    audio: imp.kit.audio,
    generation: imp.kit.generation,
    consistency_anchors: imp.kit.consistency_anchors,
    source: { type: imp.source, url: imp.url ?? "", license: "", imported_at: "", by: "" },
  };
}

function ContrastTable({ checks }: { checks: BrandChecks }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Texto</TableHead>
          <TableHead>Fondo</TableHead>
          <TableHead>Contraste</TableHead>
          <TableHead>Mínimo</TableHead>
          <TableHead>Estado</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {checks.contrast.map((c) => (
          <TableRow key={`${c.fg}-${c.bg}`}>
            <TableCell className="font-mono text-caption">{c.fg}</TableCell>
            <TableCell className="font-mono text-caption">{c.bg}</TableCell>
            <TableCell className="tabular-nums">{c.ratio}:1</TableCell>
            <TableCell className="tabular-nums text-text-muted">{c.min}:1</TableCell>
            <TableCell>
              <StatusBadge status={c.ok ? "done" : "failed"}>{c.ok ? "Legible" : "Insuficiente"}</StatusBadge>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function BrandEditor({
  initial,
  mode,
  imported,
  onPublished,
}: {
  initial: EditorInitial;
  mode: "create" | "edit";
  imported?: BrandImport | null;
  onPublished: (id: string, version: number) => void;
}) {
  const who = useWho();
  const voices = useApi(api.voices, [], { key: "voices", refetchOnFocus: false });
  const [id, setId] = useState(initial.id ?? "");
  const [name, setName] = useState(initial.name ?? "");
  const [description, setDescription] = useState(initial.description ?? "");
  const [colors, setColors] = useState<Record<string, string>>(() => ({
    ...Object.fromEntries(REQUIRED_COLORS.map(([r]) => [r, "#000000"])),
    ...initial.colors,
  }));
  const [fonts, setFonts] = useState<Record<string, string>>(() => ({
    display: "", heading: "", body: "", mono: "", ...initial.fonts,
  }));
  const [fontFiles, setFontFiles] = useState<FontFile[]>(initial.font_files ?? []);
  const [googleFonts, setGoogleFonts] = useState<{ family: string; weights: number[]; license: string }[]>([]);
  const [gfFamily, setGfFamily] = useState("");
  const [gfWeights, setGfWeights] = useState("400, 700, 900");
  const [gfError, setGfError] = useState<string>();
  const [newFonts, setNewFonts] = useState<File[]>([]);
  const [logos, setLogos] = useState(initial.logos ?? []);
  const [newLogos, setNewLogos] = useState<File[]>([]);
  const [newLogoVariant, setNewLogoVariant] = useState("primary");
  const [motion, setMotion] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(initial.motion ?? {}).map(([k, v]) => [k, String(v)])),
  );
  const [overlay] = useState(initial.overlay ?? {});
  const [voiceId, setVoiceId] = useState(String(initial.audio?.voice_id ?? ""));
  const [musicLufs, setMusicLufs] = useState(String(initial.audio?.music_lufs ?? ""));
  const [promptPrefix, setPromptPrefix] = useState(initial.generation?.prompt_prefix ?? "");
  const [negative, setNegative] = useState(initial.generation?.negative_prompt ?? "");
  const [anchors, setAnchors] = useState((initial.consistency_anchors ?? []).join("\n"));
  const [checks, setChecks] = useState<BrandChecks>();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<number>();
  const [failure, setFailure] = useState<string>();

  // Contraste medido en el servidor mientras se edita (misma regla que el QA de marca)
  const colorKey = JSON.stringify(colors);
  useEffect(() => {
    const t = setTimeout(() => {
      api.checkColors(colors).then(setChecks).catch(() => setChecks(undefined));
    }, 400);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [colorKey]);

  const extraRoles = Object.keys(colors).filter((r) => !REQUIRED_COLORS.some(([x]) => x === r));
  const unmappedColors = useMemo(
    () => (imported?.unmapped ?? []).filter((u) => u.type === "color" || typeof u.value === "string"),
    [imported],
  );

  const addGoogleFont = async () => {
    setGfError(undefined);
    const family = gfFamily.trim();
    const weights = gfWeights.split(",").map((w) => Number(w.trim())).filter((w) => w >= 100 && w <= 900);
    if (!family) return setGfError("Escribe la familia, p. ej. Inter");
    try {
      const r = await api.googleFont(family);
      if (!r.accepted) return setGfError(`${family}: ${r.license ? `licencia ${r.license} no admitida` : "no está en Google Fonts"}`);
      setGoogleFonts((g) => [...g.filter((x) => x.family !== family), { family, weights: weights.length ? weights : [400], license: r.license }]);
      setGfFamily("");
    } catch (e) {
      setGfError(e instanceof Error ? e.message : String(e));
    }
  };

  const validate = () => {
    const errs: Record<string, string> = {};
    if (mode === "create" && !/^[a-z0-9][a-z0-9-]{1,47}$/.test(id)) errs.id = "Minúsculas, números y guiones (2-48)";
    if (!name.trim()) errs.name = "Pon un nombre";
    for (const [r] of FONT_ROLES) if (!fonts[r]?.trim()) errs[`font-${r}`] = "Indica la familia";
    for (const [k, v] of Object.entries(motion)) if (v.trim() && !Number.isFinite(Number(v))) errs[`motion-${k}`] = "Número";
    if (!who.name.trim()) errs.who = "Indica tu nombre";
    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const publish = async () => {
    if (!validate()) return;
    who.commit();
    setBusy(true);
    setFailure(undefined);
    const uploadedLogos = newLogos.map((f) => ({ variant: newLogoVariant, file: safeName(f.name) }));
    const uploadedFonts = newFonts.map((f) => ({
      family: fonts.body || f.name, weight: 400, style: "normal", file: safeName(f.name), license: "", source: "upload",
    }));
    const kit = {
      name: name.trim(),
      description: description.trim(),
      colors,
      fonts,
      font_files: [...fontFiles, ...uploadedFonts],
      logos: [...logos, ...uploadedLogos],
      motion: Object.fromEntries(Object.entries(motion).filter(([, v]) => v.trim()).map(([k, v]) => [k, Number(v)])),
      overlay,
      audio: {
        ...(initial.audio ?? {}),
        ...(voiceId ? { voice_id: voiceId } : { voice_id: undefined }),
        ...(musicLufs.trim() ? { music_lufs: Number(musicLufs) } : {}),
      },
      generation: { prompt_prefix: promptPrefix.trim(), negative_prompt: negative.trim() },
      consistency_anchors: anchors.split("\n").map((s) => s.trim()).filter(Boolean),
      source: initial.source && initial.source.type !== "seed" ? initial.source : { type: "manual", url: "", license: "", imported_at: "", by: "" },
    };
    const fd = new FormData();
    fd.set("kit", JSON.stringify(kit));
    fd.set("create", String(mode === "create"));
    fd.set("google_fonts", JSON.stringify(googleFonts.map(({ family, weights }) => ({ family, weights }))));
    newLogos.forEach((f) => fd.append("logos", f));
    newFonts.forEach((f) => fd.append("fonts", f));
    try {
      const r = await api.publishBrand(mode === "create" ? id : (initial.id as string), fd, setProgress);
      invalidate("brand-kits");
      onPublished(r.id, r.version);
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e)); // se conserva lo editado
    } finally {
      setBusy(false);
      setProgress(undefined);
    }
  };

  return (
    <div className="flex flex-col gap-8">
      {imported && (
        <Card className="flex flex-col gap-2 p-4">
          <h2 className="text-lead font-medium">Propuesta importada</h2>
          <p className="text-text-muted">
            {imported.tokens} tokens leídos{imported.url ? ` de ${imported.url}` : ""}.{" "}
            {imported.missing.length
              ? `Sin asignar todavía: ${imported.missing.join(", ")}. Elige un color o una familia para cada uno.`
              : "Todos los roles tienen valor: revísalos antes de publicar."}
          </p>
        </Card>
      )}

      <Section id="kit-data" title="Datos">
        <Card className="grid gap-6 md:grid-cols-2">
          {mode === "create" && (
            <Field label="Id" hint="Fijo para siempre: lo citan las campañas (brand)." error={errors.id}>
              {(a) => <Input {...a} value={id} onChange={(e) => setId(e.target.value)} className="font-mono" autoComplete="off" />}
            </Field>
          )}
          <Field label="Nombre" error={errors.name}>
            {(a) => <Input {...a} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label="Descripción" className="md:col-span-2">
            {(a) => <Textarea {...a} value={description} onChange={(e) => setDescription(e.target.value)} rows={2} />}
          </Field>
        </Card>
      </Section>

      <Section id="kit-colors" title="Colores por rol" description="Los 8 roles que usa el grafismo son obligatorios; añade roles propios si los necesitas.">
        <Card className="flex flex-col gap-6">
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {REQUIRED_COLORS.map(([role, help]) => (
              <li key={role} className="flex flex-col gap-2">
                <span className="font-mono text-caption font-medium">{role}</span>
                <ColorPicker value={colors[role]} onChange={(v) => setColors((c) => ({ ...c, [role]: v.toUpperCase() }))} label={`Color ${role}`} />
                <span className="text-caption text-text-muted">{help}</span>
              </li>
            ))}
            {extraRoles.map((role) => (
              <li key={role} className="flex flex-col gap-2">
                <span className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-caption font-medium">{role}</span>
                  <button
                    type="button"
                    className="cursor-pointer rounded-sm p-1 text-text-muted hover:text-text"
                    onClick={() => setColors(({ [role]: _, ...rest }) => rest)}
                  >
                    <Trash2 className="size-4" aria-hidden />
                    <span className="sr-only">Quitar el rol {role}</span>
                  </button>
                </span>
                <ColorPicker value={colors[role]} onChange={(v) => setColors((c) => ({ ...c, [role]: v.toUpperCase() }))} label={`Color ${role}`} />
              </li>
            ))}
          </ul>
          <div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                const n = `extra_${extraRoles.length + 1}`;
                setColors((c) => ({ ...c, [n]: "#888888" }));
              }}
            >
              <Plus className="size-4" aria-hidden />
              Añadir rol
            </Button>
          </div>
          {unmappedColors.length > 0 && (
            <div className="flex flex-col gap-2">
              <h3 className="text-body font-medium">Tokens importados sin rol</h3>
              <p className="text-caption text-text-muted">Pulsa un token para usarlo en el rol que elijas abajo.</p>
              <UnmappedPicker tokens={unmappedColors} onPick={(role, hex) => setColors((c) => ({ ...c, [role]: hex }))} roles={Object.keys(colors)} />
            </div>
          )}
          {checks && (
            <div className="flex flex-col gap-3">
              <h3 className="text-body font-medium">Contraste y daltonismo</h3>
              <ContrastTable checks={checks} />
              {checks.colorblind.some((c) => !c.ok) && (
                <p className="text-caption text-status-awaiting-fg">
                  ok y error se confunden con daltonismo: acompaña siempre el color con icono o texto.
                </p>
              )}
            </div>
          )}
        </Card>
      </Section>

      <Section id="kit-fonts" title="Tipografías" description="Familias por rol. Para que el render las tenga, descárgalas de Google Fonts (solo OFL/Apache) o sube los ficheros con licencia.">
        <Card className="flex flex-col gap-6">
          <div className="grid gap-4 md:grid-cols-2">
            {FONT_ROLES.map(([role, help]) => (
              <Field key={role} label={`${role} · ${help}`} error={errors[`font-${role}`]}>
                {(a) => <Input {...a} value={fonts[role] ?? ""} onChange={(e) => setFonts((f) => ({ ...f, [role]: e.target.value }))} />}
              </Field>
            ))}
          </div>
          <div className="grid gap-4 md:grid-cols-[1fr_200px_auto] md:items-end">
            <Field label="Google Fonts: familia" error={gfError}>
              {(a) => <Input {...a} value={gfFamily} onChange={(e) => setGfFamily(e.target.value)} placeholder="Inter" />}
            </Field>
            <Field label="Pesos">
              {(a) => <Input {...a} value={gfWeights} onChange={(e) => setGfWeights(e.target.value)} className="font-mono" />}
            </Field>
            <Button variant="secondary" onClick={() => void addGoogleFont()}>
              Añadir
            </Button>
          </div>
          {(fontFiles.length > 0 || googleFonts.length > 0) && (
            <ul className="flex flex-col gap-2" aria-label="Ficheros de tipografía">
              {fontFiles.map((f) => (
                <li key={f.file || `${f.family}-${f.weight}`} className="flex items-center justify-between gap-2 rounded-md border border-border p-2">
                  <span>
                    {f.family} {f.weight}
                    {f.style === "italic" ? " itálica" : ""} <span className="font-mono text-caption text-text-muted">{f.file} · {f.license || "sin licencia indicada"}</span>
                  </span>
                  <Button variant="ghost" size="sm" onClick={() => setFontFiles((fs) => fs.filter((x) => x !== f))}>
                    <Trash2 className="size-4" aria-hidden />
                    <span className="sr-only">Quitar {f.file}</span>
                  </Button>
                </li>
              ))}
              {googleFonts.map((g) => (
                <li key={g.family} className="flex items-center justify-between gap-2 rounded-md border border-dashed border-border p-2">
                  <span>
                    {g.family} {g.weights.join(", ")}{" "}
                    <span className="text-caption text-text-muted">Google Fonts · {g.license} · se descarga al publicar</span>
                  </span>
                  <Button variant="ghost" size="sm" onClick={() => setGoogleFonts((gs) => gs.filter((x) => x !== g))}>
                    <Trash2 className="size-4" aria-hidden />
                    <span className="sr-only">Quitar {g.family}</span>
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <Field label="Subir ficheros de tipografía" hint="TTF, OTF, WOFF o WOFF2 (máx. 5 MB). Asegúrate de tener licencia para usarlas en vídeo.">
            {(a) => (
              <FileDrop {...a} files={newFonts} onChange={setNewFonts} multiple accept=".ttf,.otf,.woff,.woff2,font/*" maxBytes={5 * MB} prompt="Arrastra las tipografías o elígelas" />
            )}
          </Field>
        </Card>
      </Section>

      <Section id="kit-logos" title="Logos">
        <Card className="flex flex-col gap-6">
          {logos.length > 0 && (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {logos.map((lg) => (
                <li key={lg.file} className="flex flex-col gap-2 rounded-md border border-border p-3">
                  {initial.logo_urls?.[lg.file] ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={initial.logo_urls[lg.file]} alt={`Logo ${lg.variant}`} className="h-16 w-full rounded-sm bg-surface-muted object-contain" />
                  ) : (
                    <span className="grid h-16 place-items-center rounded-sm bg-surface-muted text-caption text-text-muted">{lg.file}</span>
                  )}
                  <span className="flex items-center justify-between gap-2 text-caption">
                    <span>{lg.variant}</span>
                    <Button variant="ghost" size="sm" onClick={() => setLogos((ls) => ls.filter((x) => x !== lg))}>
                      <Trash2 className="size-4" aria-hidden />
                      <span className="sr-only">Quitar el logo {lg.file}</span>
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          {imported?.logos?.length ? (
            <p className="text-caption text-text-muted">
              Logos declarados en la web importada (descárgalos y súbelos si tienes derecho a usarlos):{" "}
              {imported.logos.map((u) => (
                <a key={u} href={u} target="_blank" rel="noreferrer" className="mr-2 break-all text-primary hover:underline">
                  {u}
                </a>
              ))}
            </p>
          ) : null}
          <div className="grid gap-4 md:grid-cols-[1fr_200px]">
            <Field label="Subir logos" hint="SVG (sin scripts), PNG o WEBP, máx. 15 MB.">
              {(a) => (
                <FileDrop {...a} files={newLogos} onChange={setNewLogos} multiple accept=".svg,.png,.webp,image/svg+xml,image/png,image/webp" maxBytes={15 * MB} prompt="Arrastra los logos o elígelos" />
              )}
            </Field>
            <Field label="Variante de los nuevos">
              {(a) => <Select {...a} value={newLogoVariant} onValueChange={setNewLogoVariant} options={LOGO_VARIANTS} />}
            </Field>
          </div>
        </Card>
      </Section>

      <Section id="kit-motion" title="Movimiento" description="Tiempos (ms), desplazamientos (px) y curvas del grafismo. Llegan al HTML como --brand-motion-*.">
        <Card className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(motion).map(([k, v]) => (
            <Field key={k} label={k} error={errors[`motion-${k}`]}>
              {(a) => <Input {...a} value={v} inputMode="decimal" onChange={(e) => setMotion((m) => ({ ...m, [k]: e.target.value }))} className="font-mono" />}
            </Field>
          ))}
          {Object.keys(motion).length === 0 && <p className="text-text-muted">Sin valores de movimiento: el grafismo usa los de su plantilla.</p>}
        </Card>
      </Section>

      <Section id="kit-voice" title="Voz y generación" description="Cómo suena y cómo se generan imágenes y vídeos de la marca: la usan voice-artist y genai-artist.">
        <Card className="grid gap-6 md:grid-cols-2">
          <Field label="Voz de la marca" hint="Voz de la biblioteca por defecto para sus locuciones.">
            {(a) => (
              <Select
                {...a}
                value={voiceId || "none"}
                onValueChange={(v) => setVoiceId(v === "none" ? "" : v)}
                options={[{ value: "none", label: "Sin voz fija" }, ...(voices.data ?? []).filter((x) => !x.error).map((x) => ({ value: x.id, label: x.display_name }))]}
              />
            )}
          </Field>
          <Field label="Loudness de la música (LUFS)" hint="Vacío = el de la plataforma.">
            {(a) => <Input {...a} value={musicLufs} inputMode="decimal" onChange={(e) => setMusicLufs(e.target.value)} className="font-mono" />}
          </Field>
          <Field label="Prefijo de prompt" hint="Se antepone a los prompts de imagen y vídeo (estilo, luz, paleta).">
            {(a) => <Textarea {...a} value={promptPrefix} onChange={(e) => setPromptPrefix(e.target.value)} rows={3} />}
          </Field>
          <Field label="Prompt negativo">{(a) => <Textarea {...a} value={negative} onChange={(e) => setNegative(e.target.value)} rows={3} />}</Field>
          <Field label="Anclas de consistencia" hint="Una por línea: lo que no cambia nunca (p. ej. «logo arriba a la izquierda»)." className="md:col-span-2">
            {(a) => <Textarea {...a} value={anchors} onChange={(e) => setAnchors(e.target.value)} rows={3} />}
          </Field>
        </Card>
      </Section>

      <Section id="kit-publish" title="Publicar">
        <Card className="flex flex-col gap-6">
          <WhoField who={who} error={errors.who} />
          {Object.keys(errors).filter((k) => k !== "who").length > 0 && (
            <p role="alert" className="text-caption text-danger">
              Revisa los campos marcados.
            </p>
          )}
          {failure && <ErrorState title="No se pudo publicar el kit" message={failure} />}
          <div className="flex flex-wrap items-center gap-4">
            <Button onClick={() => void publish()} disabled={busy}>
              {busy ? "Publicando…" : mode === "create" ? "Publicar v1" : "Publicar versión nueva"}
            </Button>
            <p className="text-caption text-text-muted" aria-live="polite">
              {progress !== undefined
                ? `Subiendo… ${Math.round(progress * 100)} %`
                : "Se guarda en el lago como versión inmutable; las campañas ya lanzadas siguen con la suya."}
            </p>
          </div>
        </Card>
      </Section>
    </div>
  );
}

function UnmappedPicker({
  tokens,
  roles,
  onPick,
}: {
  tokens: BrandImport["unmapped"];
  roles: string[];
  onPick: (role: string, hex: string) => void;
}) {
  const [role, setRole] = useState(roles[0]);
  return (
    <div className="flex flex-col gap-3">
      <div className="w-64">
        <Select aria-label="Rol al que asignar" value={role} onValueChange={setRole} options={roles.map((r) => ({ value: r, label: r }))} />
      </div>
      <ul className="flex flex-wrap gap-2">
        {tokens.slice(0, 40).map((t) => {
          const hex = typeof t.value === "string" ? t.value : "";
          if (!/^#[0-9a-f]{3,8}$/i.test(hex)) return null;
          return (
            <li key={t.path}>
              <button
                type="button"
                onClick={() => onPick(role, hex.slice(0, 7).toUpperCase())}
                className="flex cursor-pointer items-center gap-2 rounded-md border border-border px-2 py-1 text-caption hover:border-primary"
              >
                {/* muestra del token: dato importado */}
                <span aria-hidden className="size-4 rounded-sm border border-border" style={{ background: hex }} />
                <span className="font-mono">{t.path}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
