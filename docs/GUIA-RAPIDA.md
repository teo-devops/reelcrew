# Guía rápida de Studio 🎬

Para quien dirige, produce o revisa. No hace falta saber programar.

---

## En un minuto

Escribes un **brief** con los vídeos que quieres, cada uno con su **temática**. Un equipo de agentes
lo convierte en piezas listas para cada red social: plan creativo, montaje, color, sonido, grafismo,
copy y control de calidad. **Tú decides en los momentos clave** y el resto avanza solo.

```
Brief ─▶ Plan creativo ─▶ Producción por vídeo y red ─▶ Control de calidad ─▶ Entregado
            ✋ apruebas         ✋ picture lock · look · versión final       ✋ revisión final
```

✋ = te toca a ti. Hasta que decides, esa parte espera. No se pierde nada.

---

## Lo más habitual: subir tus vídeos y que se rehagan con IA

1. **Empezar** (en el menú, junto a Resumen) te enseña si la plataforma está lista: IA de los agentes,
   GPU para imagen, vídeo y voz, y acabado. Lo que esté en rojo o ámbar dice qué falta. En local, todo lo
   levanta `make kind-up` (también la GPU); solo tienes que poner tu clave de Claude (o LiteLLM) en `.env`.
2. **Sube tus vídeos** en Material (o dentro de Nueva campaña). Se guardan tal cual y nunca se tocan.
3. **Nueva campaña** → por cada vídeo, marca su material y **Qué hacer con este vídeo**:
   - **Montaje**: «Montaje nuevo con cortes» lo reestructura; «Mantener mi montaje» respeta tu vídeo y
     añade todo encima (sin cortes ni color); «Que decida la IA».
   - **Subtítulos · Gráficos y animaciones · Voz en off · Planos generados con IA · Imágenes y portada ·
     Color y sonido**: lo que marques **se hace seguro**; lo que no, lo decide la IA según el objetivo.
   - **Intensidad**: *Ligero* pule lo que hay (ritmo, subtítulos); *Medio* reestructura y añade grafismo
     y algún plano generado; *A fondo* lo rehace (nuevo hook, animación en todo el vídeo, planos generados
     a partir de fotogramas de tu material).
4. **Aprueba** en Aprobaciones: el plan (verás qué se va a hacer en cada entregable), el montaje, el look y
   la versión final.

Para **probar piezas sueltas** sin agentes (una imagen, un clip de vídeo, una locución), usa el
**Playground**: con «Usar como entrada» conviertes una imagen generada en un vídeo.

---

## Dónde está cada cosa

| Para… | Abre | Dirección (en local) |
|---|---|---|
| Lanzar campañas, seguirlas, aprobar, ver jobs, material, voces, plantillas y capacidades | **Web de producción** | http://localhost:3001 |
| Revisar vídeo fotograma a fotograma | **Kitsu** | http://localhost:8090 |
| Ver qué hizo un agente paso a paso (equipo técnico) | **Langfuse** | http://localhost:3000 |

Si trabajas en el servidor del estudio, cambia `localhost` por la dirección que te dé tu equipo.

---

## 1. Lanzar una campaña

1. En la web, pulsa **Nueva campaña**.
2. **Datos de la campaña.** Título y objetivo son obligatorios: qué debe pensar, sentir o hacer la
   audiencia. Audiencia, marca, tono, fecha límite y restricciones son opcionales. Pon una
   restricción por línea; por ejemplo: «Música solo de la librería licenciada».
3. **Vídeos.** Añade uno por pieza; en un vlog, uno por episodio. Para cada vídeo:
   - **Título** y **temática**, que es de qué trata ese vídeo.
   - **Plataformas**: en qué redes se publica (TikTok, Reels, Shorts…). Elige al menos una.
   - **Material**: los clips que ya están en bronze. Si aún no lo están, pulsa **Subir material** ahí mismo
     (o en **Biblioteca → Material**): vídeo, foto o audio, desde el móvil o el ordenador.
   - **Idioma** y **voz**: en qué idioma va la locución, el copy y los subtítulos de ese vídeo (español o
     inglés) y con qué voz de la biblioteca. Si no eliges, se usan los de la campaña.
   - **Qué hacer con este vídeo**: montaje, tratamientos e intensidad (ver «Lo más habitual», arriba).
4. Pulsa **Lanzar campaña**. Si el botón está gris, la nota de al lado te dice qué falta.

> 🎨 **¿Quieres que los vídeos generados con IA salgan de Higgsfield?** Por defecto se generan en la GPU
> del estudio. Si para una campaña prefieres Higgsfield, pídeselo a Claude al lanzarla (ver punto 4) o
> díselo al equipo técnico. Tiene coste por uso.

> 💡 Deja activado **«Requiere aprobación humana»**. Si lo desactivas, nada se para a esperar tu
> visto bueno.

---

## 2. Seguir la campaña

En **Campañas** ves todas. El número en amarillo son **las aprobaciones que esperan por ti**. Abre
una campaña y verás:

- **Pendiente de ti.** Lo que tienes que revisar, y dónde: aquí en la web o en Kitsu.
- **Plan creativo.** Concepto y mensaje clave.
- **Un bloque por vídeo.** Dentro, cada red social con su **mapa de tareas**: quién hace qué y en qué
  orden.
- **Actividad de los agentes**, a la derecha, en vivo. Ves qué está haciendo cada agente y qué
  herramienta usa en cada momento.

**Qué significa cada estado:**

| Estado | Qué está pasando |
|---|---|
| Pendiente | Aún no le toca: espera a una tarea anterior |
| En curso | Un agente está trabajando en ella |
| Esperando revisión | Terminó y espera tu decisión ✋ |
| Hecho | Aprobado o terminado |
| Fallido | Algo falló y se agotaron los reintentos automáticos |
| Rechazado | Se rechazó más veces de las permitidas, o caducó sin respuesta |

No hace falta recargar la página: se actualiza sola.

---

## 3. Aprobar o rechazar

### En la web: plan creativo, textos y revisión final

1. En **Pendiente de ti**, pulsa **Revisar**.
2. Lee **Qué revisar**, los **criterios de aceptación** y, si hubo intentos anteriores, sus notas.
3. Escribe tu nombre. La web lo recuerda para la próxima vez.
4. Elige una opción:
   - **Aprobar**: la campaña sigue adelante.
   - **Rechazar con notas**: las notas son obligatorias. El agente rehace el trabajo siguiéndolas.

### En Kitsu: vídeo (picture lock, look y versión final)

1. En **Pendiente de ti**, pulsa **Revisar en Kitsu**. Se abre la tarea con el vídeo.
2. Míralo. Puedes **dibujar y comentar sobre cualquier fotograma**.
3. Cambia el estado de la tarea:
   - **Done**: aprobado.
   - **Retake** + un comentario: rechazado. El comentario le llega al agente como instrucciones.

En menos de un minuto la campaña se entera sola: no tienes que volver a la web.

### Cómo escribir buenas notas

Sé concreto y di **qué** cambiar y **dónde**:

- ✅ «El hook tarda: empieza en el plano del salto (segundo 4). Música más baja bajo la voz.»
- ✅ «Look demasiado frío; más cálido en pieles, sin tocar el cielo.»
- ❌ «No me convence.» El agente no sabrá qué cambiar.

### Bueno saber

- Cada pieza admite **3 rondas de cambios**. Si sigue sin convencerte, se marca como rechazada y se
  entrega el resto.
- Si nadie responde en **14 días**, la aprobación caduca y esa parte se detiene.
- Si **rechazas el plan creativo 3 veces**, la campaña se detiene antes de producir nada.

---

## 4. Desde Claude, hablando

Si usas Claude Desktop o Claude Code con este proyecto, puedes pedirlo con palabras:

- «Lanza una campaña de 2 episodios de vlog: uno sobre cómo elegir zapatilla y otro sobre mi primer
  trail, para TikTok y Shorts.»
- «¿Qué aprobaciones tengo pendientes?»
- «Enséñame qué hay que revisar en el plan creativo de la campaña cmp-…»
- «Rechaza el copy de TikTok: más directo, sin emojis.»
- «Lanza la campaña del brief de ejemplo, pero genera el b-roll de vídeo con Higgsfield.»
- «Haz la voz en off del vídeo 1 con mi voz.» (la voz tiene que estar registrada; ver abajo)

### Tu voz clonada para las locuciones

1. Graba 10-30 s hablando con naturalidad, en una habitación sin eco ni ruido (WAV, mono, 48 kHz).
2. Regístrala en la web (Biblioteca → Voces → Nueva voz) o con
   `studio-voice register mi-voz grabacion.wav --accent es-ES` (`en-US` o `en-GB` si es en inglés; el
   documento de consentimiento, `--consent`, es opcional).
3. En el brief, pon `"voice_id": "mi-voz"` (o una voz por vídeo, con su idioma). Los entregables con
   locución la usarán.

La voz se genera por bloques de 30 s como máximo; si un bloque suena raro, se regenera solo ese.
Para un hook donde la entonación lo es todo, graba tú la frase y se cambia solo el timbre.

Antes de aprobar nada, Claude te enseña qué estás aprobando.

---

## 5. Si algo no va

| Ves… | Qué hacer |
|---|---|
| «No se pudo cargar…» con un botón **Reintentar** | Pulsa Reintentar. Si se repite, avisa al equipo técnico. |
| «Reconectando…» en la actividad de los agentes | Se arregla solo; la página sigue actualizándose cada pocos segundos. |
| Una aprobación de vídeo aparece en la web y no en Kitsu | Kitsu no estaba disponible en ese momento: revísala en la web, funciona igual. |
| Al decidir, la página cambia a «Ya está aprobado / rechazado por…» | Otra persona (o Kitsu) decidió antes que tú. No hay que hacer nada. |
| Una tarea en **Fallido** | Pide al equipo técnico que mire la traza en Langfuse (enlace en la cabecera de la campaña). |

---

## Pequeño glosario

- **Brief**: lo que pides. Objetivo, audiencia, tono y vídeos.
- **Vídeo / temática**: cada pieza de la campaña y de qué trata.
- **Entregable**: un vídeo en una red concreta, por ejemplo el episodio 1 en TikTok.
- **Aprobación (gate)**: un punto donde la producción espera tu decisión.
- **Picture lock**: el montaje queda cerrado; a partir de ahí se trabajan color, sonido y grafismo.
- **Look**: el estilo de color.
- **Bronze / Silver / Gold**: material original (intocable), versiones de trabajo y piezas aprobadas
  listas para publicar.

---

¿Montar o configurar el entorno? Eso está en [SETUP.md](SETUP.md). ¿Cómo funciona por dentro? En
[ARCHITECTURE.md](ARCHITECTURE.md).
