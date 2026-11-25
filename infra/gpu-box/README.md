# GPU box: ComfyUI dedicado fuera del cluster

Despliegue por defecto para ComfyUI (ver `docs/adr/0002-gpu-y-desacople.md`).

- **Rendimiento:** CUDA corre directamente sobre el driver del host (en Docker o nativo, da igual).
  Lo que marca la diferencia es tener los modelos en **NVMe local** y la instancia **siempre caliente**.
- **Sin puertos abiertos:** ComfyUI escucha solo en `127.0.0.1`. El worker edge sale hacia Temporal y lakeFS.
- **Una GPU = un ComfyUI + un worker**, con una familia de modelos por cola (`comfy-video`, `comfy-image`).
- **Sin Docker:** puedes ejecutar ComfyUI nativo y `uv run studio-comfy-edge` con las mismas variables.
- **Workstation de edición con 1 sola GPU:** NO ejecutes aquí un worker de generación: competiría por
  VRAM con Resolve. Con 2 GPUs: Resolve en la 0 y ComfyUI + worker en la 1 (`CUDA_VISIBLE_DEVICES=1`).
- **Uso interactivo del artista:** abre ComfyUI en esa máquina vía túnel/VPN. Para que el agente
  no le pise, para el worker mientras trabaja (`docker compose stop worker-0`) o usa otra GPU.

## En tu propia máquina (lo hace `make kind-up`)

Si la máquina tiene una GPU NVIDIA que Docker pueda usar, `make kind-up` deja también la GPU funcionando:
1. descarga los pesos que piden las plantillas (`config/models.yaml`, ~18 GB la primera vez) a
   `MODELS_DIR` (por defecto `~/.cache/studio/comfy-models`; se conservan al borrar el clúster);
2. construye la imagen de ComfyUI (`infra/docker/comfyui.Dockerfile`, versión y nodos fijados) si cambió;
3. arranca `infra/gpu-box/docker-compose.local.yml` (proyecto `studio-gpu`): ComfyUI en
   `127.0.0.1:8188` (`--lowvram` con 12 GB o menos) y un worker por cola: `comfy-image`, `comfy-video` y
   `comfy-voice`, que hablan con el kind por `localhost:7233` (Temporal) y `localhost:8000` (lakeFS).

Ajustes en `.env`: `STUDIO_GPU=off` (no arrancarla), `STUDIO_GPU_MODELS=image,video,voice` (qué pesos),
`MODELS_DIR=…`. Logs: `docker compose -p studio-gpu -f infra/gpu-box/docker-compose.local.yml logs -f`.
Con una sola GPU de 8 GB, los jobs de imagen, vídeo y voz se turnan: es normal que esperen en cola.

## Voz en off (`gen.voice`)

El worker `worker-voice-0` atiende la cola `comfy-voice` contra el mismo ComfyUI. La imagen de ComfyUI
(`COMFYUI_IMAGE`) debe incluir, con versión fijada:

```bash
cd /opt/ComfyUI/custom_nodes
git clone https://github.com/wildminder/ComfyUI-Chatterbox.git
git -C ComfyUI-Chatterbox checkout 7175b1e42d652e12482da57c1b44f74194649c4a   # la que usan las plantillas
pip install -r ComfyUI-Chatterbox/requirements.txt resemble-perth            # perth = marca de agua
```

Y los pesos en `models/` (si no, se descargan en el primer job, ~2,6 GB cada uno): el pack
`chatterbox` (multilingüe v3 + conversión de voz) y `chatterbox-multilingual-es-es` (castellano).
Prueba de humo tras desplegar: registra una voz (`studio-voice register ...`) y lanza un bloque corto
con `capabilities.voiceover`; escucha el resultado antes de abrir la cola a campañas.

## Conectarla a un cluster en la nube (despliegue híbrido)

La máquina solo hace conexiones **salientes**: hacia Temporal (gRPC 7233) y hacia lakeFS (HTTPS). En `.env`:

```bash
# Temporal Cloud
STUDIO_TEMPORAL_ADDRESS=<namespace>.<account>.tmprl.cloud:7233
STUDIO_TEMPORAL_NAMESPACE=<namespace>.<account>
STUDIO_TEMPORAL_API_KEY=...
# …o tu Temporal expuesto con mTLS
# STUDIO_TEMPORAL_TLS=true  STUDIO_TEMPORAL_TLS_CERT=/etc/studio/client.pem  STUDIO_TEMPORAL_TLS_KEY=...
STUDIO_LAKEFS_ENDPOINT=https://lakefs.studio.example.com
STUDIO_LAKEFS_ACCESS_KEY=...   STUDIO_LAKEFS_SECRET_KEY=...
```

Con la GPU apagada o saturada, los jobs esperan en su cola y, si hay desborde configurado
(`overflow` en `config/capabilities.yaml` + RunPod), pasan a la GPU en la nube pasados unos minutos.
