"use client";
import {
  Activity,
  Bot,
  CircleCheckBig,
  Clapperboard,
  Cpu,
  Database,
  Film,
  FlaskConical,
  LayoutDashboard,
  Layers,
  type LucideIcon,
  Menu,
  MonitorSmartphone,
  Mic,
  Palette,
  Plus,
  Rocket,
  Server,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { ThemeSwitch } from "./theme-switch";

type NavItem = { href: string; label: string; icon: LucideIcon; badge?: "approvals" };
const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Estudio",
    items: [
      { href: "/", label: "Inicio", icon: LayoutDashboard },
      { href: "/campaigns", label: "Mis vídeos", icon: Clapperboard },
      { href: "/approvals", label: "Por revisar", icon: CircleCheckBig, badge: "approvals" },
      { href: "/playground", label: "Playground", icon: FlaskConical },
    ],
  },
  {
    group: "Biblioteca",
    items: [
      { href: "/material", label: "Material", icon: Database },
      { href: "/references", label: "Referencias", icon: Film },
      { href: "/brand", label: "Marca", icon: Palette },
      { href: "/voices", label: "Voces", icon: Mic },
      { href: "/templates", label: "Plantillas", icon: Layers },
    ],
  },
  {
    group: "Sistema",
    items: [
      { href: "/start", label: "Primeros pasos", icon: Rocket },
      { href: "/jobs", label: "Trabajos", icon: Workflow },
      { href: "/capabilities", label: "Capacidades", icon: Cpu },
      { href: "/platforms", label: "Plataformas", icon: MonitorSmartphone },
      { href: "/agents", label: "Agentes", icon: Bot },
      { href: "/services", label: "Servicios", icon: Server },
      { href: "/health", label: "Salud", icon: Activity },
    ],
  },
];

/** A dónde lleva «Crear vídeo» (el asistente de un vídeo). */
export const CREATE_HREF = "/create";

const APPROVALS_POLL_MS = 30_000;

function isActive(path: string, href: string) {
  if (href === "/") return path === "/";
  // crear tiene su propio acceso (el botón «Crear vídeo»): no marca «Mis vídeos»
  if (href === "/campaigns" && path === CREATE_HREF) return false;
  // un gate se revisa desde «Por revisar»
  if (href === "/approvals" && path.startsWith("/gates/")) return true;
  return path === href || path.startsWith(`${href}/`);
}

/** Los enlaces agrupados (Producción, Biblioteca, Sistema): la misma lista en la barra y en el menú móvil. */
function NavGroups({ path, approvals, touch, onNavigate }: {
  path: string;
  approvals: number;
  /** Menú móvil: filas de 44 px para el dedo. */
  touch?: boolean;
  onNavigate?: () => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      {NAV.map((g) => (
        <div key={g.group || "inicio"} className="flex flex-col">
          {g.group && (
            <p className="px-2 pt-1 text-caption font-medium uppercase tracking-wide text-text-muted">{g.group}</p>
          )}
          <ul className="flex flex-col">
            {g.items.map((n) => {
              const active = isActive(path, n.href);
              const Icon = n.icon;
              return (
                <li key={n.href}>
                  <Link
                    href={n.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-2 rounded-md px-2 text-body whitespace-nowrap transition-colors",
                      touch ? "h-11" : "h-8",
                      active
                        ? "bg-surface-muted font-medium text-text"
                        : "text-text-muted hover:bg-surface-muted hover:text-text",
                    )}
                  >
                    <Icon className={cn("size-4 shrink-0", active && "text-primary")} aria-hidden />
                    <span className="flex-1">{n.label}</span>
                    {n.badge === "approvals" && approvals > 0 && (
                      <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-sm bg-status-awaiting-bg px-1 text-caption font-medium tabular-nums text-status-awaiting-fg">
                        {approvals}
                        <span className="sr-only"> pendientes</span>
                      </span>
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

/** La marca: la luz de tally (el punto de «en directo») y el nombre en estrecha, como rotulación de claqueta. */
function Brand() {
  return (
    <Link href="/" className="inline-flex items-center gap-2 text-text">
      <span aria-hidden className="size-2 rounded-full bg-primary" />
      <span className="font-narrow text-lead font-semibold uppercase">
        ReelCrew
      </span>
    </Link>
  );
}

/** La acción principal de toda la web: crear un vídeo. */
function NewCampaign({ path }: { path: string }) {
  return (
    <Link
      href={CREATE_HREF}
      aria-current={path === CREATE_HREF ? "page" : undefined}
      className="inline-flex h-10 items-center gap-1 rounded-md bg-primary px-3 text-caption font-semibold text-on-primary transition-colors hover:bg-primary-hover lg:h-8"
    >
      <Plus className="size-4" aria-hidden />
      Crear vídeo
    </Link>
  );
}

function ThemeRow({ touch }: { touch?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-2 border-t border-border px-4 py-3">
      <span className="text-caption font-medium uppercase tracking-wide text-text-muted" aria-hidden>
        Tema
      </span>
      <ThemeSwitch touch={touch} />
    </div>
  );
}

/**
 * Marco de todas las páginas. En escritorio, barra lateral fija con la navegación por secciones (Producción,
 * Biblioteca, Sistema), el contador de aprobaciones en vivo y el tema. En móvil, una barra fina con un menú
 * desplegable con lo mismo. Los enlaces a las herramientas (Temporal, lakeFS…) viven en Sistema → Servicios.
 * `aside` opcional: columna lateral (p.ej. actividad en vivo).
 */
export function AppShell({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  const path = usePathname();
  const [menu, setMenu] = useState(false);
  // Si la ventana pasa a escritorio con el menú abierto, se cierra (allí la navegación ya está a la vista)
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 64rem)");
    const close = () => wide.matches && setMenu(false);
    wide.addEventListener("change", close);
    return () => wide.removeEventListener("change", close);
  }, []);
  const { data: inbox } = useApi(() => api.inbox(), [], { key: "inbox:pending", pollMs: APPROVALS_POLL_MS });
  const approvals = inbox?.length ?? 0;

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[var(--layout-nav)_minmax(0,1fr)]">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-surface focus:p-2"
      >
        Saltar al contenido
      </a>
      {/* Móvil: barra fina + menú desplegable */}
      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border bg-surface px-2 lg:hidden">
        <Sheet open={menu} onOpenChange={setMenu}>
          <SheetTrigger
            aria-label={approvals > 0 ? `Abrir menú (${approvals} aprobaciones pendientes)` : "Abrir menú"}
            className="relative inline-flex size-10 cursor-pointer items-center justify-center rounded-md text-text-muted hover:bg-surface-muted hover:text-text"
          >
            <Menu className="size-5" aria-hidden />
            {approvals > 0 && (
              <span
                aria-hidden
                className="absolute top-1 right-1 inline-flex h-4 min-w-4 items-center justify-center rounded-sm bg-status-awaiting-bg px-1 text-caption leading-none font-medium tabular-nums text-status-awaiting-fg"
              >
                {approvals}
              </span>
            )}
          </SheetTrigger>
          <SheetContent title="Navegación" closeLabel="Cerrar menú">
            <nav aria-label="Principal" className="flex-1 overflow-y-auto px-2 pb-4">
              <NavGroups path={path} approvals={approvals} touch onNavigate={() => setMenu(false)} />
            </nav>
            <ThemeRow touch />
          </SheetContent>
        </Sheet>
        <div className="flex-1">
          <Brand />
        </div>
        <NewCampaign path={path} />
      </header>
      {/* Escritorio: barra lateral fija */}
      <header className="hidden border-r border-border bg-surface lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex h-14 items-center justify-between gap-4 px-4">
          <Brand />
          <NewCampaign path={path} />
        </div>
        <nav aria-label="Principal" className="flex-1 overflow-y-auto px-2 pb-4">
          <NavGroups path={path} approvals={approvals} />
        </nav>
        <ThemeRow />
      </header>
      <div
        className={cn(
          "mx-auto w-full max-w-(--layout-max) px-4 py-8 md:px-8",
          aside && "grid gap-8 xl:grid-cols-[minmax(0,1fr)_var(--layout-aside)]",
        )}
      >
        <main id="contenido" className="flex min-w-0 flex-col gap-8">
          {children}
        </main>
        {aside && <aside className="min-w-0">{aside}</aside>}
      </div>
    </div>
  );
}
