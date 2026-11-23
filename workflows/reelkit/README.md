# Plantillas reelkit (capacidad `gfx.overlay`, proveedor `reelkit`)

Una carpeta = una plantilla aprobada:
- `manifest.yaml`: `engine: reelkit`, `description`, `params` (tipados, con `required`) y `defaults`.
- `panels.py`: un panel por bloque (`p_<clave>(self, c, t, a)`) y `PANELS = {clave: función}`, con las
  primitivas de `studio.gfx.scene` (cajas con glow, píldoras, flechas, chips, marco HUD, iconos).

Los jobs solo rellenan parámetros (`capabilities.plan_overlay`). Cambiar `panels.py` es un PR revisado:
`tests/test_gfx.py` compara fotogramas de referencia de `llm-agent-harness` y comprueba zonas protegidas.

| Plantilla | Para qué |
|---|---|
| `a-b-c-explainer` | Genérica: tres conceptos con título + hasta 4 puntos que entran con su palabra |
| `llm-agent-harness` | Episodio de referencia (diagramas propios por bloque); test de regresión |
