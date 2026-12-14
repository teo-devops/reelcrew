# Contribuir a ReelCrew

Gracias por querer mejorar ReelCrew. Idioma de trabajo del repo: español (issues y PR también en inglés).

## Antes de empezar
- Lee [CLAUDE.md](CLAUDE.md): son las reglas comunes que siguen tanto los agentes como las personas
  (bronze inmutable, ramas de campaña en lakeFS, lo determinista con herramientas, roles sin nombres de
  aplicaciones…).
- Para un cambio grande (un rol, una capacidad, un proveedor), abre primero una issue o propón un ADR
  en `docs/adr/`.

## Flujo
1. Fork y rama desde `main`.
2. `cp .env.example .env && make install`, y `make test` antes de abrir el PR
   (`uv run ruff check src tests` y `uv run pytest -q`; en `web/`, `npm run typecheck` y `npm run build`).
3. Un PR = un cambio con su porqué. Si toca la web, añade una captura.
4. Nunca subas media (va al lago) ni secretos (`.env*` está ignorado salvo `.env.example`).

## Firma de origen (DCO)
No pedimos CLA. Cada commit lleva la línea `Signed-off-by` del
[Developer Certificate of Origin 1.1](https://developercertificate.org/), que certifica que tienes derecho
a aportar ese código bajo la licencia del proyecto:

```bash
git commit -s -m "Qué cambia y por qué"
```

Tu aportación se publica bajo **Apache-2.0** ([LICENSE](LICENSE)). Si copias código de terceros, debe tener
una licencia compatible (MIT, BSD, Apache-2.0); añade su cabecera con origen, commit y SPDX, y una fila en
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). El código AGPL o GPL no se copia.

## Conducta
Este proyecto sigue el [Código de conducta](CODE_OF_CONDUCT.md).
