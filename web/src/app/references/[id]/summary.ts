/** Resumen en lenguaje llano de las medidas de una referencia (lo que una persona quiere saber de un vistazo). */
type Measured = Record<string, Record<string, unknown>>;

export const get = (m: Measured, path: string): unknown =>
  path.split(".").reduce<unknown>((o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined), m);
const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const fmt = (v: number, d = 1) => Number(v.toFixed(d)).toLocaleString("es-ES");

export function plainSummary(m: Measured): string[] {
  const out: string[] = [];
  const asl = num(get(m, "rhythm.asl_s"));
  if (asl !== undefined) {
    const pace = asl < 1.5 ? "muy rápido" : asl < 3 ? "rápido" : asl < 6 ? "pausado" : "lento";
    const shots = num(get(m, "rhythm.shots"));
    out.push(`Montaje ${pace}: corta cada ${fmt(asl)} s de media${shots ? ` (${shots} planos)` : ""}.`);
  }
  const hook = num(get(m, "rhythm.hook_cuts"));
  const first = num(get(m, "speech.first_word_s"));
  if (hook !== undefined)
    out.push(
      `Arranque: ${hook === 0 ? "ningún corte" : `${hook} corte${hook === 1 ? "" : "s"}`} en los 3 primeros segundos` +
        (first !== undefined ? ` y la primera palabra a los ${fmt(first)} s.` : "."),
    );
  const wpm = num(get(m, "speech.wpm"));
  if (!wpm) out.push("Sin voz: no se detecta habla.");
  else out.push(`Habla a ${Math.round(wpm)} palabras por minuto${wpm > 170 ? " (rápido)" : wpm < 120 ? " (pausado)" : ""}.`);
  if (num(get(m, "text.subtitles.count"))) {
    const band = num(get(m, "text.subtitles.band_y")) ?? 0.7;
    const where = band < 0.4 ? "arriba" : band < 0.66 ? "en el centro" : "abajo";
    const wph = num(get(m, "text.subtitles.words_per_hit"));
    const upper = (num(get(m, "text.subtitles.uppercase")) ?? 0) >= 0.6;
    out.push(
      `Subtítulos ${where} de la pantalla${wph ? `, de ${Math.round(wph)} palabra${Math.round(wph) === 1 ? "" : "s"} cada vez` : ""}${upper ? ", en mayúsculas" : ""}.`,
    );
  } else out.push("Sin subtítulos quemados.");
  const titles = num(get(m, "text.titles.count"));
  if (titles) out.push(`${titles} rótulo${titles === 1 ? "" : "s"} con texto que no se dice.`);
  const punch = num(get(m, "motion.punch_ins_per_min"));
  if (punch) out.push(`Acerca la imagen de golpe (punch-in) ${fmt(punch)} veces por minuto.`);
  const music = get(m, "audio.music_bed");
  if (music !== undefined) out.push(music ? "Música de fondo bajo la voz." : "Sin música de fondo.");
  return out;
}

/** Valores de la lectura de diseño (enums del modelo) en palabras. */
export const LABELS: Record<string, string> = {
  // energía
  low: "baja", medium: "media", high: "alta",
  // fuentes
  sans_bold: "sin serifa, gruesa", sans_regular: "sin serifa, normal", condensed: "estrecha", serif: "con serifa",
  display: "de titular", handwritten: "manuscrita", mono: "monoespaciada", mixed: "varias",
  // animación y fondo del subtítulo
  none: "ninguna", pop: "aparece de golpe", fade: "fundido", typewriter: "máquina de escribir", bounce: "rebote",
  karaoke: "karaoke (se ilumina al decirla)", slide: "desliza", other: "otra",
  box: "caja de color", outline: "contorno", shadow: "sombra",
  // elementos gráficos
  pill: "pastilla", lower_third: "rótulo inferior", title_card: "cartón de título", arrow: "flecha", callout: "llamada",
  emoji: "emoji", sticker: "pegatina", progress_bar: "barra de progreso", icon: "icono", frame: "marco", logo: "logo",
  counter: "contador",
  // posición y frecuencia
  top: "arriba", middle: "centro", bottom: "abajo", left: "izquierda", right: "derecha", full: "pantalla completa",
  varies: "varía", rare: "poco", regular: "a menudo", constant: "siempre",
  // transiciones medidas
  cut: "corte seco", flash: "destello", whip: "barrido",
  dissolve: "encadenado",
};
export const say = (v: string) => LABELS[v] ?? v;
