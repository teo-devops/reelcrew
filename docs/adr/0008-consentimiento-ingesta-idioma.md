# ADR-0008 · Consentimiento opcional, subida de material desde la web e idioma por vídeo

Fecha: 2026-11-24 · Estado: aceptado · Modifica: ADR-0005 (punto 3)

## Contexto
- El alta de una voz exigía un documento de consentimiento firmado y, sin él, la voz no generaba. El equipo
  lo considera una barrera excesiva para su uso (voces propias del equipo, mayoritariamente).
- El material original solo entraba en bronze con la CLI `studio-ingest`; el contenido llega a menudo del
  móvil o de un cliente y hace falta subirlo desde la web.
- El contenido es en español e inglés. La normalización del guion para síntesis estaba fijada en español
  (números, unidades y siglas), y la campaña tenía una sola voz.

## Decisión
1. **Consentimiento opcional.** El documento se puede subir con la voz (queda en
   `bronze/_voices/<id>/v<n>/` y la web lo muestra), pero no es obligatorio ni se exige declaración: una voz
   sin documento se registra y genera igual («Sin documento» en la web). Se mantienen:
   - la **revocación** (`revoked.yaml`), que bloquea todas las versiones;
   - la regla de los agentes: **solo voces de la biblioteca**, nunca imitar a una persona real.
   La responsabilidad de tener permiso para clonar una voz ajena queda en quien la registra.
2. **Subida de material desde la web** (`POST /assets/upload`), un fichero por petición, con la misma
   convención y garantías que `studio-ingest` (`ingest_file`):
   - `bronze/{proyecto}/{fecha}/{origen}/{fichero}`, sha256, sidecar `.probe.json` y nunca sobrescribe;
   - tipo por contenido (magic bytes): vídeo MP4/MOV/WebM (tope `STUDIO_UPLOAD_MAX_MB`, 4 GB por defecto),
     foto JPG/PNG/WebP/HEIC (50 MB) y audio (500 MB);
   - en Material y dentro de Nueva campaña. Los RAW de cámara siguen por la CLI.
   El listado de material oculta los sidecars y las bibliotecas internas (`_voices`, `_brand`).
3. **Inglés.** Acentos `en-US` y `en-GB` → idioma `en`, modelo Chatterbox multilingüe v3. El acento lo pone
   la grabación de referencia, no el modelo. La normalización del guion es por idioma: en inglés, miles con
   coma, decimales con punto («three point five»), años como años («twenty twenty-four»), «$5» → «five
   dollars» y siglas deletreadas en inglés.
4. **Idioma y voz por vídeo.** `VideoTopic.language` (es / en) y `VideoTopic.voice_id`; vacíos heredan los
   de la campaña (`Brief.language`, `Brief.voice_id`). Locución, copy y subtítulos siguen el idioma del vídeo.

## Consecuencias
- Registrar una voz es más rápido; la plataforma ya no prueba que hubiera permiso.
- Turbo (modelo solo inglés, más rápido) queda como mejora: hay que descargarlo en `infra/gpu-box` y
  comprobar que el nodo de ComfyUI lo admite.
- Una subida de varios GB pasa por la API: un ingress delante necesita un tope de cuerpo acorde
  (`docs/DEPLOYMENT.md`).
