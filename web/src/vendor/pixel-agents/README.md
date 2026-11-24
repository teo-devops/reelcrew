# pixel-agents (vendorizado)

Motor de la oficina pixel-art de la página **Agentes**. Origen: [pixel-agents-hq/pixel-agents](https://github.com/pixel-agents-hq/pixel-agents),
commit `4dd14d612fd3`, licencia MIT (ver `LICENSE`). El arte de personajes parte del pack Metro City de JIK-A-4 (CC0).

Solo se copia el cierre de imports del motor (`office/engine`, `office/layout`, `office/sprites`,
`characters/*`) y lo que usa de `core/`, con la misma estructura de carpetas. El arte y los muebles van
a `web/public/vendor/pixel-agents/` (mismo origen: el canvas puede leer sus píxeles).

Cambios respecto al original (cada fichero lo dice en su cabecera):
- imports relativos sin extensión `.js` (Turbopack no traduce `.js` → `.ts`);
- `characters/loadWardrobe.ts`: sin `import.meta.glob` de Vite; las piezas se piden por URL;
- `studio/loadOffice.ts`: adaptado de `browserMock.ts`; monta el catálogo de muebles en el navegador;
- `assetManifest.ts`: generado (lista de ficheros servidos).

Nuestro código está fuera: `src/lib/office.ts` (adaptador AG-UI → motor) y
`src/components/studio/agent-office.tsx`.

## Actualizar a otro commit
1. Descarga el tarball del commit en un directorio vacío (no ejecutes nada de él).
2. `python3 -I scripts/vendor_pixel_agents.py <dir-extraído> web` (copia, cabeceras, imports y assets).
3. Vuelve a aplicar el cambio de `loadWardrobe.ts` (está marcado en su cabecera) y revisa
   `studio/loadOffice.ts` contra el nuevo `browserMock.ts`.
4. `cd web && npm run typecheck && npm run build`, y actualiza el commit aquí y en `THIRD_PARTY_NOTICES.md`.
