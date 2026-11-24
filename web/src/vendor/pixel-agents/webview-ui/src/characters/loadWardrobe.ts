// SPDX-License-Identifier: MIT
// Vendorizado de pixel-agents-hq/pixel-agents@4dd14d612fd3 (webview-ui/src/characters/loadWardrobe.ts).
// Modificado por studio-agents (carga de las piezas, ver abajo).
// Cambio (studio-agents): imports relativos sin extensión (Turbopack no traduce .js -> .ts).
// Copyright (c) 2026 Pablo De Lucca. Ver web/src/vendor/pixel-agents/LICENSE y THIRD_PARTY_NOTICES.md.
/**
 * Decode the wardrobe in the browser. Every art/ PNG is inlined into the bundle as a data
 * URI: a canvas can read a data: image back, while one served from another origin (VS
 * Code's webview resource host) would taint it.
 */

import manifest from './art/wardrobe.json';
import { decodeSheet } from './sheet';
import { EYE_FOLDERS } from './slots';
import { decodeWardrobe, parseWardrobeManifest, type Rgba, type Wardrobe } from './wardrobe';

// Cambio (studio-agents): en Next no hay import.meta.glob de Vite. Las piezas se sirven desde
// public/vendor/pixel-agents/art (mismo origen, así el canvas puede leer sus píxeles) y la lista la
// genera la vendorización en assetManifest.ts.
import { ASSET_MANIFEST } from '../../../assetManifest';

const pngs: Record<string, string> = Object.fromEntries(
  ASSET_MANIFEST.art.map((name) => [`./art/${name}.png`, `/vendor/pixel-agents/art/${name}.png`]),
);

export async function decodePng(url: string): Promise<Rgba> {
  const img = new Image();
  img.src = url;
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = img.width;
  canvas.height = img.height;
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0);
  return ctx.getImageData(0, 0, img.width, img.height);
}

let loading: Promise<Wardrobe> | null = null;

/** The wardrobe, decoded once. */
export function loadWardrobe(): Promise<Wardrobe> {
  loading ??= Promise.all(
    Object.entries(pngs).map(
      async ([file, url]) =>
        [file.replace(/^\.\/art\//, '').replace(/\.png$/, ''), await decodePng(url)] as const,
    ),
  ).then((files) => decodeWardrobe(parseWardrobeManifest(manifest), new Map(files), EYE_FOLDERS));
  return loading;
}

/** A custom item's base64 PNG as sheet pixels; null when it doesn't decode to a sheet (decodeSheet). */
export async function decodeItemPng(png: string): Promise<Uint8ClampedArray | null> {
  try {
    return decodeSheet(await decodePng(`data:image/png;base64,${png}`));
  } catch {
    return null;
  }
}
