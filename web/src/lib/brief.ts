/**
 * Lo común a los dos formularios que crean vídeos (el asistente «Crear vídeo» y la campaña de varios vídeos):
 * el esquema de lo que hay que hacer con cada vídeo (espejo de VideoTreatments en studio/models.py), sus valores
 * por defecto, los atajos de intención y cómo se arma cada vídeo del Brief.
 */
import { z } from "zod";

export const treatmentsSchema = z.object({
  edit: z.enum(["auto", "new_edit", "keep_edit"]),
  captions: z.boolean(),
  motion: z.boolean(),
  voiceover: z.boolean(),
  genai: z.boolean(),
  images: z.boolean(),
  grade_mix: z.boolean(),
  resolve_session: z.boolean(),
  intensity: z.enum(["light", "medium", "full"]),
});
export type Treatments = z.infer<typeof treatmentsSchema>;

export const emptyTreatments = (): Treatments => ({
  edit: "auto",
  captions: false,
  motion: false,
  voiceover: false,
  genai: false,
  images: false,
  grade_mix: false,
  resolve_session: false,
  intensity: "medium",
});

export const LANGUAGES = [
  { value: "es", label: "Español" },
  { value: "en", label: "English" },
] as const;

/** Cómo se empieza un vídeo. Cada atajo rellena lo que hará el estudio (se puede cambiar en el último paso). */
export type Intent = "polish" | "remix" | "idea";
export const INTENTS: Record<Intent, { title: string; text: string; needsMaterial: boolean; treatments: Treatments }> = {
  polish: {
    title: "Pulir mi vídeo",
    text: "Ya lo tienes montado: subtítulos, color y sonido, sin tocar tus cortes.",
    needsMaterial: true,
    treatments: { ...emptyTreatments(), edit: "keep_edit", captions: true, grade_mix: true, intensity: "light" },
  },
  remix: {
    title: "Reel nuevo con mi material",
    text: "Subes los clips; el estudio elige los mejores momentos, monta y rotula.",
    needsMaterial: true,
    treatments: { ...emptyTreatments(), edit: "new_edit", captions: true, motion: true, grade_mix: true },
  },
  idea: {
    title: "Desde una idea",
    text: "Sin grabar nada: guion, voz en off, planos generados y portada.",
    needsMaterial: false,
    treatments: {
      ...emptyTreatments(),
      edit: "new_edit",
      captions: true,
      motion: true,
      voiceover: true,
      genai: true,
      images: true,
      intensity: "full",
    },
  },
};
export const isIntent = (v: string | null | undefined): v is Intent => v === "polish" || v === "remix" || v === "idea";

/** Un vídeo del Brief (VideoTopic) a partir de lo que rellenó la persona. `kinds`: tipo de cada fichero elegido. */
export function briefVideo(
  x: {
    title: string;
    topic: string;
    notes: string;
    platforms: string[];
    assets: string[];
    language: "es" | "en";
    voice_id: string;
    style_reference: string;
    treatments: Treatments;
  },
  kinds: Record<string, string>,
) {
  return {
    title: x.title.trim(),
    topic: x.topic.trim(),
    notes: x.notes.trim(),
    platforms: x.platforms,
    language: x.language,
    voice_id: x.voice_id,
    style_reference: x.style_reference,
    treatments: x.treatments,
    source_assets: x.assets.map((path) => ({ layer: "bronze", path, kind: kinds[path] ?? "other" })),
  };
}
