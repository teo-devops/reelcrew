# Organización del contenido en capas (medallón para media)

| Capa   | Contenido                                                        | Quién escribe     | Mutabilidad        |
|--------|------------------------------------------------------------------|-------------------|--------------------|
| BRONZE | Originales de cámara, audio, entregas de cliente + `.probe.json` | data-wrangler     | write-once         |
| SILVER | proxies, audio, transcripciones, escenas, contact sheets, tags, genAI, EDL/OTIO, renders de revisión, masters candidatos, copy | roles creativos | versionado por rama |
| GOLD   | masters aprobados por plataforma + captions + thumb + copy + manifest | qa-supervisor (vía pipeline) | solo merge tras QA + gate |

## Rutas
```
bronze/{project}/{yyyy-mm-dd}/{device}/{original}
silver/{project}/{asset_id}/{proxy.mp4|audio.wav|transcript.json|scenes.json|contact.jpg|tags.json}
silver/{project}/{asset_id}/genai/{run_id}/...
silver/{campaign}/{deliverable_id}/{review_vN.mp4|master_vN.mp4|color/*.png|copy.json|captions.srt}
gold/{campaign}/{deliverable_id}/v{n}/{platform}/{master.mp4|captions.srt|thumb.png|copy.json}
gold/{campaign}/{deliverable_id}/v{n}/manifest.json
```

## Ramas (lakeFS)
- `main`: bronze compartido + gold publicado. Nadie escribe a mano.
- `campaign-<id>`: todo el trabajo de una campaña. Commits por rol (`[colorist] look v2`).
- Promoción a gold = `merge campaign-<id> → main` con metadatos de QA. Revertible con un revert.

## Linaje
Cada asset silver lleva `meta.source` → bronze. Cada manifest gold lista sus outputs y el informe QA.
De un post publicado puedes llegar al clip de cámara original y a la sesión de agente que lo cortó
(`TaskResult.session_id`).

## Búsqueda semántica (opcional, recomendada)
`asset_index` en Postgres + pgvector: embeddings de frames y segmentos de transcripción. Permite a
los agentes pedir "planos de amanecer con corredor de espaldas" en vez de revisar todo el material.
