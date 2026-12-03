# ADR-0012 · Benchmark de estilo: de un vídeo de referencia a una línea de diseño medible

Fecha: 2026-12-01 · Estado: aceptado · Amplía: ADR-0006 (grafismo como capa) y ADR-0011 (transcripción)

## Contexto
- Las personas del estudio trabajan «a lo» de un creador, una marca o una tendencia, y hasta ahora el estilo
  se describía con palabras en el brief. Ningún agente podía comprobar si un master se parecía a lo pedido.
- Lo que hacen los creadores que montan con Claude (búsqueda del 2026-12-01): transcribir, que el modelo lea
  la transcripción y escriba la lista de cortes, y que ffmpeg o Remotion ejecuten. El gusto no lo pone el
  modelo: viene de plantillas y referencias. Las skills de análisis de referencias (reel-teardown, claude-video,
  watchvideo, motion-analyse) coinciden en lo mismo: muestrear fotogramas con presupuesto (más densos en el
  hook) y medir desde los fotogramas, sin adivinar. Las herramientas comerciales de «copiar estilo» (Sparki,
  CreaEditAI, TopView) sacan ritmo, transiciones, tratamiento de texto y zooms, y los aplican a material nuevo.
- Ninguna herramienta abierta lo hace todo, pero las piezas existen: PySceneDetect (cortes), Whisper (habla),
  OCR en fotogramas (texto en pantalla), OpenCV (escala entre fotogramas) y la visión del modelo, por imágenes
  y con un máximo por petición.

## Decisión
1. **Referencias en la biblioteca** (rama `main`, como voces y marcas):
   - el vídeo va a `bronze/_references/{ref}/`;
   - el análisis va a `silver/_references/{ref}/` (`measures.json`, transcripción, hojas de fotogramas,
     `style.json`, `STYLE.md`).
2. **Dos capas, cada una de quien sabe hacerla** (regla 3):
   - `media.benchmark` (studio-media) **mide**:
     - ritmo: ASL, cortes por minuto, cortes en el hook y curva por tramos;
     - habla: WPM, muletillas, pausas, primera palabra;
     - texto en pantalla con OCR (RapidOCR): separa subtítulo (repite lo dicho) de rótulo; del subtítulo da
       banda, altura, mayúsculas, palabras por golpe, sincronía y color;
     - punch-ins y zooms lentos (ORB + afín), transiciones por ventana de luma y nitidez, paleta (k-means) y
       audio (música bajo la voz, SFX en cortes).
     Además saca hojas de fotogramas 3×3 con su tiempo: el hook a 2 fps, uno por plano y uno por rótulo, hasta
     60 fotogramas.
   - `text.style` (studio-agents): el creative-director **lee el diseño** sobre las hojas, las medidas y
     `transcript.md`, y devuelve un `StyleProfile` solo cualitativo: tono, elementos gráficos y su posición,
     fuente, animación y resaltado del subtítulo, transiciones, hook, estructura, qué copiar y qué no. El modelo
     no tiene campos numéricos, así que no puede contradecir una medida.
   - `ReferenceWorkflow` los encadena como jobs de capacidad (rutas, colas y reintentos de siempre).
3. **Aplicar** (`benchmark.apply.style_to_params`, puro):
   - el estilo se traduce a parámetros del motor `ass` (banda, tamaño, mayúsculas, palabras por golpe,
     animación) y a criterios de montaje (ASL ±25 %, cortes en el hook, punch-ins por minuto);
   - **las safe zones de nuestra red y el color de la marca no se negocian**: un subtítulo que cae bajo la
     interfaz se sube y se dice en `adjusted`;
   - `Brief.style_reference` y `VideoTopic.style_reference` llevan el estilo al entregable: la ficha va al plan
     creativo, los criterios medibles al productor y los parámetros a `plan_overlay`.
4. **Conformidad en QA** (`style_match`): el master se mide con la misma función que la referencia y se listan
   los desvíos. Avisa, no bloquea, porque el estilo es una guía y hay desvíos justificados.
5. **Benchmark de varias** (`compare_references`): por medida, media, rango y coeficiente de variación.
   Si la dispersión es ≤ 20 %, «lo comparten»; si es mayor, «lo que les distingue». Se cuentan también los
   elementos gráficos comunes. El resultado se guarda en `silver/_benchmarks/{título}/`.
6. **Superficies**: la web (Biblioteca → Referencias: subir, ficha, hojas, comparador; el selector «Estilo de
   referencia» en Nueva campaña), la API `/references` y el MCP `analyze_reference`, `reference_style` y
   `compare_references`. La skill de oficio es `style-benchmark` y no nombra aplicaciones.

## Consecuencias
- Hay una dependencia nueva en el extra `enrich`: `rapidocr-onnxruntime`. Usa onnxruntime, que ya estaba, y
  funciona en CPU.
- El análisis tarda minutos por referencia (OCR a 3 fps sobre 720 px), en studio-media.
- Las medidas son heurísticas: transiciones y punch-ins se detectan por umbrales. Fallan con estilos
  extremos, como el glitch o el texto animado sobre todo el plano. Cada sección se mide aparte, y un fallo
  queda en `errors` sin tirar el resto.
- No se descarga de redes (sin yt-dlp): las referencias se suben como fichero, lo que evita problemas de
  términos de uso y garantiza el original.
