---
name: media-ingest-bronze
description: Ingesta de material original a la capa bronze con checksum, sidecar de metadatos y convención de rutas. Úsala al recibir tarjetas, descargas o entregas de clientes.
---
# Ingesta a BRONZE

## Convención
`bronze/{project}/{yyyy-mm-dd}/{device}/{nombre_original}` + `{nombre_original}.probe.json`

Dos entradas, misma convención y mismas garantías (sha256, sidecar, nunca sobrescribe):
- **Web** (Biblioteca → Material → «Subir material», o desde Nueva campaña): vídeo MP4/MOV/WebM, foto
  JPG/PNG/WebP/HEIC y audio, para lo que llega del móvil o de un cliente. Queda quién lo subió.
- **CLI** `studio-ingest`: tarjetas completas y RAW de cámara (BRAW, R3D, MXF).

## Pasos (CLI)
1. Verifica que el origen está completo (mismo nº de ficheros y tamaño que la tarjeta / entrega).
2. Ejecuta: `studio-ingest <carpeta> --project <p> --device <cam> --date <yyyy-mm-dd>`
3. Revisa la salida: `skip` significa que ya existía (bronze es inmutable; no se reemplaza).
4. Si un RAW (BRAW/R3D) no es legible por ffprobe, el sidecar guarda el error: es normal,
   la NLE de acabado lo leerá. No conviertas el original.
5. Commit descriptivo (lo hace el CLI) y anota en el brief qué carpeta bronze corresponde.

## Nunca
- Renombrar, recodificar o "limpiar" originales.
- Mezclar proyectos en una misma ruta.
- Subir a bronze material generado o editado (eso es silver).
