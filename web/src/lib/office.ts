/**
 * La oficina de Agentes: el motor de pixel-agents (vendorizado en src/vendor/pixel-agents) movido por la
 * actividad de NUESTROS agentes (eventos AG-UI de la API), no por terminales de Claude Code.
 *
 * Un personaje por rol (id = posición en `roles` + 1). Los estados de la plataforma se traducen a lo que
 * el motor sabe pintar: trabajar = sentado tecleando, leer = leyendo, esperar GPU = bocadillo de espera,
 * gate pendiente = bocadillo de permiso, libre = se levanta y pasea.
 */
import { DEFAULT_CHARACTER_PROFILES } from "@/vendor/pixel-agents/core/src/defaultCharacterProfiles";
import { loadOfficeAssets } from "@/vendor/pixel-agents/studio/loadOffice";
import { loadWardrobe } from "@/vendor/pixel-agents/webview-ui/src/characters/loadWardrobe";
import { startOfficeSync } from "@/vendor/pixel-agents/webview-ui/src/characters/officeSprites";
import { CharacterRenderer } from "@/vendor/pixel-agents/webview-ui/src/characters/renderer";
import { startGameLoop } from "@/vendor/pixel-agents/webview-ui/src/office/engine/gameLoop";
import { OfficeState } from "@/vendor/pixel-agents/webview-ui/src/office/engine/officeState";
import { renderFrame } from "@/vendor/pixel-agents/webview-ui/src/office/engine/renderer";
import { migrateLayoutColors } from "@/vendor/pixel-agents/webview-ui/src/office/layout/layoutSerializer";
import { setProviderCapabilities } from "@/vendor/pixel-agents/webview-ui/src/office/toolUtils";
import type { OfficeLayout } from "@/vendor/pixel-agents/webview-ui/src/office/types";
import { TILE_SIZE, TileType } from "@/vendor/pixel-agents/webview-ui/src/office/types";
import type { AgentState } from "./types";

/** Posición en pantalla (px CSS, relativa al canvas) de cada rol: la capa de etiquetas la usa. */
export type RolePositions = Record<string, { x: number; y: number }>;

export interface StudioOffice {
  /** Lo que hace ahora un rol. `waitingHuman` = tiene un gate pendiente. */
  setRole(role: string, state: AgentState, opts?: { tool?: string; waitingHuman?: boolean }): void;
  /** Rol bajo un punto (px CSS relativos al canvas), o null. */
  roleAt(x: number, y: number): string | null;
  select(role: string | null): void;
  stop(): void;
}

const LABEL_EVERY_MS = 120;
const HEAD_PX = 30;

export async function createStudioOffice(
  canvas: HTMLCanvasElement,
  roles: string[],
  onPositions: (p: RolePositions) => void,
): Promise<StudioOffice> {
  setProviderCapabilities({ readingTools: ["Read", "Grep", "Glob", "WebFetch", "WebSearch"], subagentToolNames: [] });
  const [layout, wardrobe] = await Promise.all([loadOfficeAssets(), loadWardrobe()]);
  const renderer = new CharacterRenderer(wardrobe);
  const stopSync = startOfficeSync({
    subscribe: () => () => {},
    getState: () => ({ renderer, profiles: DEFAULT_CHARACTER_PROFILES }) as never,
  });

  const os = new OfficeState();
  if (layout && (layout as OfficeLayout).version === 1) os.rebuildFromLayout(migrateLayoutColors(layout as OfficeLayout));
  const profiles = DEFAULT_CHARACTER_PROFILES.length;
  const idOf = new Map(roles.map((r, i) => [r, i + 1]));
  const roleOf = new Map(roles.map((r, i) => [i + 1, r]));
  // Las repeticiones de un perfil se visten con otros colores (repeat): 12 roles con 6 perfiles
  roles.forEach((_, i) => os.addAgent(i + 1, i % profiles, Math.floor(i / profiles), undefined, true));
  for (const id of idOf.values()) os.setAgentActive(id, false);

  let zoom = 1;
  let pan = { x: 0, y: 0 };
  let offset = { x: 0, y: 0 };
  let lastLabels = 0;
  const dpr = () => window.devicePixelRatio || 1;

  const resize = () => {
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(rect.width * dpr()));
    canvas.height = Math.max(1, Math.round(rect.height * dpr()));
    const l = os.getLayout();
    // Solo cuenta lo que se pinta: el layout reserva filas y columnas vacías (VOID)
    let c0 = l.cols, c1 = -1, r0 = l.rows, r1 = -1;
    os.tileMap.forEach((row, y) => row.forEach((t, x) => {
      if (t === TileType.VOID) return;
      c0 = Math.min(c0, x); c1 = Math.max(c1, x); r0 = Math.min(r0, y); r1 = Math.max(r1, y);
    }));
    if (c1 < 0) { c0 = 0; c1 = l.cols - 1; r0 = 0; r1 = l.rows - 1; }
    const w = (c1 - c0 + 1) * TILE_SIZE, h = (r1 - r0 + 1) * TILE_SIZE;
    // Zoom entero (pixel-art nítido) que hace caber la parte visible, centrada
    zoom = Math.max(1, Math.floor(Math.min(canvas.width / w, canvas.height / h)));
    pan = { x: (l.cols / 2 - (c0 + c1 + 1) / 2) * TILE_SIZE * zoom, y: (l.rows / 2 - (r0 + r1 + 1) / 2) * TILE_SIZE * zoom };
  };
  resize();

  const loop = startGameLoop(canvas, {
    update: (dt) => os.update(dt),
    render: (ctx) => {
      const l = os.getLayout();
      const r = renderFrame(ctx, canvas.width, canvas.height, os.tileMap, os.furniture, os.getCharacters(), zoom, pan.x, pan.y,
        undefined, undefined, l.tileColors, l.cols, l.rows, l.carpetTiles, l.areas, l.areaTiles, false, null, os.pets);
      offset = { x: r.offsetX, y: r.offsetY };
      const now = performance.now();
      if (now - lastLabels >= LABEL_EVERY_MS) {
        lastLabels = now;
        const p: RolePositions = {};
        for (const [id, ch] of os.characters) {
          const role = roleOf.get(id);
          // Encima de la cabeza: el sprite mide ~2 tiles de alto sobre su punto de apoyo
          if (role) p[role] = { x: (offset.x + ch.x * zoom) / dpr(), y: (offset.y + (ch.y - HEAD_PX) * zoom) / dpr() };
        }
        onPositions(p);
      }
    },
  });
  const observer = new ResizeObserver(() => {
    resize();
    loop.redraw();
  });
  observer.observe(canvas);

  return {
    setRole(role, state, opts = {}) {
      const id = idOf.get(role);
      if (id === undefined) return;
      const active = state === "working" || state === "typing" || state === "reading" || state === "waiting_gpu";
      os.setAgentActive(id, active);
      os.setAgentTool(id, state === "reading" ? "Read" : active && state !== "waiting_gpu" ? "Write" : null);
      if (state === "waiting_gpu") os.showWaitingBubble(id, false);
      if (opts.waitingHuman) os.showPermissionBubble(id);
      else os.clearPermissionBubble(id);
    },
    roleAt(x, y) {
      const id = os.getCharacterAt((x * dpr() - offset.x) / zoom, (y * dpr() - offset.y) / zoom);
      return id === null ? null : (roleOf.get(id) ?? null);
    },
    select(role) {
      os.selectedAgentId = role ? (idOf.get(role) ?? null) : null;
    },
    stop() {
      loop.stop();
      observer.disconnect();
      stopSync();
    },
  };
}
