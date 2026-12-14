# Seguridad

## Versiones con soporte
Solo la última versión publicada (`vX.Y.Z`) y `main` reciben arreglos de seguridad.

## Cómo informar de una vulnerabilidad
No abras una issue pública. Usa un
[aviso privado de seguridad](https://github.com/teo-devops/reelcrew/security/advisories/new) con:
qué componente (API, workers, web, MCP, despliegue), cómo reproducirlo y qué impacto tiene.

Respuesta inicial en un máximo de 7 días; arreglo y aviso coordinado según la gravedad.

## Qué cuenta especialmente
- Fugas de credenciales (claves de Anthropic, S3/lakeFS, RunPod, Higgsfield) por logs, trazas o la web.
- Escritura en `gold` o en `main` de lakeFS saltándose QA o la aprobación humana.
- Escapes de los MCP fuera de lo que permite el rol (`config/routing.yaml`).
- Inyección de instrucciones a través de briefs, transcripciones o vídeos de referencia que lleve a un
  agente a actuar fuera de su rol.
