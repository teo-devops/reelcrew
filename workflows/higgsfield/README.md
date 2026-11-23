# Plantillas para Higgsfield (API)

Cada carpeta es la implementación en Higgsfield de una plantilla lógica. Si existe una carpeta con el
mismo nombre en `workflows/comfyui/`, el agente pide la plantilla por su nombre y el proveedor elegido
(GPU propia, RunPod o Higgsfield) decide qué implementación se ejecuta.

`manifest.yaml`:

```yaml
family: image | video
description: "…"
model: "higgsfield-ai/soul/v2/standard"   # ruta del modelo en api.higgsfield.ai (cópiala de su página en
                                         # console.higgsfield.ai). Sin ella, la plantilla no se ofrece.
est_usd: 0.05                            # coste estimado por petición (tope: STUDIO_HIGGSFIELD_MAX_USD_PER_JOB)
fixed: {}                                # campos del cuerpo fijados por el equipo (no los toca el agente)
params:                                  # lo que el agente puede rellenar -> campo del cuerpo (target)
  prompt: {target: prompt, required: true, type: string}
inputs:                                  # imagen de entrada (input_asset_path) -> campo que recibe la URL
  input_image: {target: image_url}
```

Los campos de cada modelo (duración, relación de aspecto, resolución, semilla…) están en la página de la
API del modelo en la consola. Añádelos a `params` o `fixed` tal como los nombra esa página.

**Plan web vs API.** El plan de higgsfield.ai (uso desde la web) y la API son productos distintos, con
saldo propio. La plataforma usa la API. Lo que el equipo genere a mano en la web se trae ingiriéndolo en
bronze (`studio-ingest`) como cualquier otro material.
