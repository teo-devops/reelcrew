# ADR-0011 · La transcripción como fuente de verdad del contenido

Fecha: 2026-11-30 · Estado: aceptado · Amplía: ADR-0006 (grafismo como capa) y ADR-0009

## Contexto
- La transcripción (faster-whisper, una entrada por palabra) era exacta pero ilegible para un LLM: los agentes
  leían miles de tiempos, y el story-editor calculaba a mano los timecodes del OTIO. Es justo lo que peor hace un
  LLM (regla 3).
- Cada agente interpretaba el vídeo por su cuenta: el motion-designer escribía a mano qué palabras resaltar, el
  glosario corregía después los nombres mal transcritos, y el copy no se comparaba con lo hablado. En la primera
  campaña, el CTA del post no coincidía con el CTA dicho.
- Un overlay hecho con otra IA (ASS, 1440×2560) mostró lo que el público ve: subtítulo palabra a palabra, color
  por tipo de término y pastillas por tema. También mostró lo que falla si nadie mide: texto bajo la interfaz
  de Instagram, una fuente no instalada, el CTA rotulado distinto del hablado y la misma palabra escrita de dos
  formas.

## Decisión
1. **Transcribir mejor**: el vocabulario del brand kit y del brief va a Whisper como hotwords y prompt
   inicial, y se guarda la confianza por palabra.
2. **Una vista para modelos** (`studio.transcript.view`). Junto a `transcript.json` se generan:
   - `sentences.json`: frases con id `sNNN`, plano, pausa, muletillas, falsos arranques y palabras dudosas;
   - `transcript.md`: una línea por frase, que es lo que leen agentes y personas.
3. **Montar por frases**: `edit_from_sentences` convierte ids en OTIO, quitando muletillas, repeticiones y
   pausas. El LLM elige qué se dice; el código calcula dónde se corta.
4. **Una capa semántica por transcripción** (`text.semantics` → `semantics.json`): capítulos con titular e
   icono, términos por clase, grafía canónica, ganchos y CTA hablado. El LLM la propone y el código la valida:
   lo que no se dice tal cual se descarta y los tiempos se ajustan a frases. Se cachea por hash.
   - La campaña la genera tras transcribir el material.
   - El motion-designer la pide sobre la transcripción del conform.
   - El plan de grafismo la usa para el color de los términos, la grafía y los capítulos.
   - El guardrail del copy compara el CTA escrito con el hablado.
5. **ASS como capa de grafismo**:
   - se puede subir un `.ass`/`.srt` hecho fuera, que pasa a ser capa obligatoria del master del vídeo;
   - el master lo quema con libass a la resolución de entrega;
   - un lint (`gfx/ass.py`) revisa safe zones, fuentes, duración, aspecto, CTA y grafías, y lo aplican el QA
     (`overlay_lint`) y el MCP `lint_overlay`;
   - el motor `ass` de `gfx.overlay` genera ese tipo de overlay desde el plan, con el lint aprobado por
     construcción.

## Consecuencias
- Los agentes gastan menos tokens y no calculan tiempos. Los nombres se escriben igual en subtítulos, rótulos
  y copy.
- Un overlay externo deja de ser una caja negra: se mide antes de entregarlo.
- Pendiente: posición del subtítulo por plano según las caras detectadas, callouts con flecha a objetos (requiere
  visión), iconos dibujados en las pastillas y diarización de hablantes.
