// SPDX-License-Identifier: MIT
// Adaptado de pixel-agents-hq/pixel-agents@4dd14d612fd3 (webview-ui/src/browserMock.ts).
// Cambio (studio-agents): imports relativos sin extensión (Turbopack no traduce .js -> .ts).
// Copyright (c) 2026 Pablo De Lucca. Ver web/src/vendor/pixel-agents/LICENSE y THIRD_PARTY_NOTICES.md.
// Cambios (studio-agents): sin Vite ni mensajes de la extensión. Lee la lista de ficheros generada al
// vendorizar (assetManifest.ts), monta el catálogo de muebles en el navegador con flattenManifest (lo que
// hacía build.ts en Node), decodifica los PNG y llama directamente a los setters del motor.

import { rgbaToHex } from '../core/src/assets/colorUtils';
import {
  FLOOR_TILE_SIZE,
  WALL_BITMASK_COUNT,
  WALL_GRID_COLS,
  WALL_PIECE_HEIGHT,
  WALL_PIECE_WIDTH,
} from '../core/src/assets/constants';
import type { FurnitureManifest, InheritedProps, ManifestGroup } from '../core/src/assets/manifestUtils';
import { flattenManifest } from '../core/src/assets/manifestUtils';
import type { CatalogEntry } from '../core/src/assets/types';
import { ASSET_MANIFEST } from '../assetManifest';
import { setFloorSprites } from '../webview-ui/src/office/floorTiles';
import { buildDynamicCatalog } from '../webview-ui/src/office/layout/furnitureCatalog';
import { setWallSprites } from '../webview-ui/src/office/wallTiles';

export const ASSET_BASE = '/vendor/pixel-agents/assets';

interface DecodedPng {
  width: number;
  height: number;
  data: Uint8ClampedArray;
}

function readSprite(png: DecodedPng, width: number, height: number, ox = 0, oy = 0): string[][] {
  const sprite: string[][] = [];
  for (let y = 0; y < height; y++) {
    const row: string[] = [];
    for (let x = 0; x < width; x++) {
      const i = ((oy + y) * png.width + ox + x) * 4;
      row.push(rgbaToHex(png.data[i], png.data[i + 1], png.data[i + 2], png.data[i + 3]));
    }
    sprite.push(row);
  }
  return sprite;
}

async function decodePng(url: string): Promise<DecodedPng> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`No se pudo cargar ${url} (${res.status})`);
  const bitmap = await createImageBitmap(await res.blob());
  const canvas = document.createElement('canvas');
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('Sin contexto 2D para decodificar PNG');
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  return { width: canvas.width, height: canvas.height, data: ctx.getImageData(0, 0, canvas.width, canvas.height).data };
}

/** Catálogo de muebles: lo que build.ts calculaba en Node, aquí con los manifest.json servidos. */
async function buildCatalog(): Promise<CatalogEntry[]> {
  const out: CatalogEntry[] = [];
  for (const folder of ASSET_MANIFEST.furniture) {
    const m = (await fetch(`${ASSET_BASE}/furniture/${folder}/manifest.json`).then((r) => r.json())) as FurnitureManifest;
    if (m.type === 'asset') {
      if (m.width == null || m.height == null || m.footprintW == null || m.footprintH == null) continue;
      const file = m.file ?? `${m.id}.png`;
      out.push({
        id: m.id, name: m.name, label: m.name, category: m.category, file,
        furniturePath: `furniture/${folder}/${file}`, width: m.width, height: m.height,
        footprintW: m.footprintW, footprintH: m.footprintH, isDesk: m.category === 'desks',
        canPlaceOnWalls: m.canPlaceOnWalls, canPlaceOnSurfaces: m.canPlaceOnSurfaces,
        backgroundTiles: m.backgroundTiles, groupId: m.id,
      } as CatalogEntry);
      continue;
    }
    if (!m.members) continue;
    const inherited: InheritedProps = {
      groupId: m.id, name: m.name, category: m.category, canPlaceOnWalls: m.canPlaceOnWalls,
      canPlaceOnSurfaces: m.canPlaceOnSurfaces, backgroundTiles: m.backgroundTiles,
      ...(m.rotationScheme ? { rotationScheme: m.rotationScheme } : {}),
    };
    const root: ManifestGroup = {
      type: 'group', groupType: m.groupType as 'rotation' | 'state' | 'animation',
      rotationScheme: m.rotationScheme, members: m.members,
    };
    for (const a of flattenManifest(root, inherited)) out.push({ ...a, furniturePath: `furniture/${folder}/${a.file}` } as CatalogEntry);
  }
  return out;
}

let loading: Promise<unknown> | null = null;

/** Carga y registra en el motor suelos, paredes y muebles; devuelve el layout por defecto. Una vez. */
export function loadOfficeAssets(): Promise<unknown> {
  loading ??= (async () => {
    const [floors, walls, catalog] = await Promise.all([
      Promise.all(ASSET_MANIFEST.floors.map(async (f) =>
        readSprite(await decodePng(`${ASSET_BASE}/floors/${f}`), FLOOR_TILE_SIZE, FLOOR_TILE_SIZE))),
      Promise.all(ASSET_MANIFEST.walls.map(async (f) => {
        const png = await decodePng(`${ASSET_BASE}/walls/${f}`);
        return Array.from({ length: WALL_BITMASK_COUNT }, (_, mask) =>
          readSprite(png, WALL_PIECE_WIDTH, WALL_PIECE_HEIGHT,
            (mask % WALL_GRID_COLS) * WALL_PIECE_WIDTH, Math.floor(mask / WALL_GRID_COLS) * WALL_PIECE_HEIGHT));
      })),
      buildCatalog(),
    ]);
    const sprites: Record<string, string[][]> = {};
    await Promise.all(catalog.map(async (e) => {
      const png = await decodePng(`${ASSET_BASE}/${e.furniturePath}`);
      sprites[e.id] = readSprite(png, e.width, e.height);
    }));
    setFloorSprites(floors);
    setWallSprites(walls);
    buildDynamicCatalog({ catalog: catalog as never, sprites });
    return ASSET_MANIFEST.defaultLayout
      ? fetch(`${ASSET_BASE}/${ASSET_MANIFEST.defaultLayout}`).then((r) => r.json())
      : null;
  })();
  return loading;
}
