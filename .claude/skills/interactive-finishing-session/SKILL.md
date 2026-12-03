---
name: interactive-finishing-session
description: Cómo llevar una sesión de acabado con una persona delante - qué contar al empezar, cómo aplicar y explicar cada cambio, qué registrar y cómo cerrar el gate (aprobar o seguir sin NLE). Úsala en la sesión interactiva de acabado (ADR-0010).
---
# Sesión interactiva de acabado

La plataforma ya preparó la timeline: montaje desde los originales, el look del colorist trasladado como punto de
partida y la página de color abierta. El grafismo NO está en la timeline: se añade como capa al renderizar el
master, así que no lo dupliques ni lo rotules en la NLE.

## Al empezar (máx. 6 líneas)
1. Qué entregable y red es, resolución y fps de la timeline.
2. Qué se trasladó del look y con qué aproximación (la CDL no reproduce ajustes selectivos por color).
3. Qué quedó pendiente (`Pendiente de la preparación` en el contexto) y, si la revisión anterior no cumplió, qué
   cifra falló.
4. Pregunta qué quiere tocar primero.

## Durante
- Un cambio cada vez; nómbralo con valores y lugar (nodo, bus, plano y timecode en segundos).
- Antes y después: exporta un fotograma del plano tocado (capacidad `media.frame` o la exportación de la NLE) y
  enséñaselo si lo pide.
- Mezcla: el master se normaliza a −14 LUFS y true peak ≤ −1 dBTP al renderizar; ajusta equilibrio (voz sobre
  música), no el nivel absoluto.
- Nada de recortes ni reencuadres que dejen caras o texto en las safe zones de la red.

## Registro (obligatorio)
`silver/{campaña}/{video}/{entregable}/finishing-session/session_r{n}.json` (vía `medallion.write_json`, rama de la campaña):
```json
{"gate": "<id>", "by": "<persona>", "changes": [{"t_s": 12.4, "where": "nodo SKIN", "what": "...", "why": "..."}],
 "frames": ["silver/.../finishing-session/r1_before_12.4.png", "silver/.../finishing-session/r1_after_12.4.png"], "result": "approved|skip"}
```

## Cerrar
- «Listo»: resume los cambios (3-6 viñetas), pide un «sí» explícito y aprueba con `studio.decide(gate_id,
  approved=true, notes=<resumen>)`. La plataforma renderiza la sesión, rehace el master con el grafismo y lo
  mide; si no cumple, abrirá otra sesión con las cifras.
- «No tengo tiempo» / «sigue sin esto»: `studio.decide(gate_id, approved=false, action="skip")`. Se entrega el
  master sin NLE, que ya existe.
