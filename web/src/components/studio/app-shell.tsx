"use client";
import {
  Activity,
  Bot,
  Boxes,
  CircleCheckBig,
  Clapperboard,
  Cpu,
  Database,
  ExternalLink,
  Film,
  FlaskConical,
  LayoutDashboard,
  Layers,
  type LucideIcon,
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
import { api } from "@/lib/api";
import type { Links } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { ThemeSwitch } from "./theme-switch";

type NavItem = { href: string; label: string; icon: LucideIcon; badge?: "approvals" };
const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "",
    items: [
      { href: "/", label: "Resumen", icon: LayoutDashboard },
      { href: "/start", label: "Empezar", icon: Rocket },
    ],
  },
  {
    group: "Producción",
    items: [
      { href: "/campaigns", label: "Campañas", icon: Clapperboard },
      { href: "/approvals", label: "Aprobaciones", icon: CircleCheckBig, badge: "approvals" },
      { href: "/jobs", label: "Jobs", icon: Workflow },
      { href: "/playground", label: "Playground", icon: FlaskConical },
    ],
  },
  {
    group: "Biblioteca",
    items: [
      { href: "/material", label: "Material", icon: Database },
      { href: "/voices", label: "Voces", icon: Mic },
      { href: "/references", label: "Referencias", icon: Film },
      { href: "/templates", label: "Plantillas", icon: Layers },
      { href: "/brand", label: "Marca", icon: Palette },
    ],
  },
  {
    group: "Sistema",
    items: [
      { href: "/capabilities", label: "Capacidades", icon: Cpu },
      { href: "/platforms", label: "Plataformas", icon: MonitorSmartphone },
      { href: "/agents", label: "Agentes", icon: Bot },
      { href: "/services", label: "Servicios", icon: Server },
      { href: "/health", label: "Salud", icon: Activity },
    ],
  },
];

const TOOLS: { key: keyof Links; label: string }[] = [
  { key: "temporal", label: "Temporal" },
  { key: "langfuse", label: "Langfuse" },
  { key: "lakefs", label: "lakeFS" },
  { key: "kitsu", label: "Kitsu" },
  { key: "comfyui", label: "ComfyUI" },
  { key: "api_docs", label: "API" },
];

const APPROVALS_POLL_MS = 30_000;

function isActive(path: string, href: string) {
  if (href === "/") return path === "/";
  // /campaigns/new tiene su propio acceso: no marca «Campañas»
  if (href === "/campaigns" && path === "/campaigns/new") return false;
  // un gate se revisa desde Aprobaciones
  if (href === "/approvals" && path.startsWith("/gates/")) return true;
  return path === href || path.startsWith(`${href}/`);
}

/**
 * Marco de todas las páginas: navegación lateral por secciones (Producción, Biblioteca, Sistema),
 * contador de aprobaciones pendientes en vivo, enlaces a las otras herramientas y `main` como región
 * de contenido. `aside` opcional: columna lateral (p.ej. actividad en vivo).
 */
export function AppShell({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  const path = usePathname();
  const { data: links } = useApi(api.links, [], { key: "links", refetchOnFocus: false });
  const { data: inbox } = useApi(() => api.inbox(), [], { key: "inbox:pending", pollMs: APPROVALS_POLL_MS });
  const approvals = inbox?.length ?? 0;

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[var(--layout-nav)_minmax(0,1fr)]">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-10 focus:rounded-md focus:bg-surface focus:p-2"
      >
        Saltar al contenido
      </a>
      <header className="border-b border-border bg-surface lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex h-14 items-center justify-between gap-4 px-4">
          <Link href="/" className="flex items-center gap-2 font-medium text-text">
            <Boxes className="size-5 text-primary" aria-hidden />
            Studio
          </Link>
          <Link
            href="/campaigns/new"
            aria-current={path === "/campaigns/new" ? "page" : undefined}
            className="inline-flex h-8 items-center gap-1 rounded-md bg-primary px-3 text-caption font-medium text-on-primary hover:bg-primary-hover"
          >
            <Plus className="size-4" aria-hidden />
            Campaña
          </Link>
        </div>
        <nav aria-label="Principal" className="overflow-x-auto px-2 pb-2 lg:flex-1 lg:overflow-y-auto lg:pb-4">
          <div className="flex gap-4 lg:flex-col">
            {NAV.map((g) => (
              <div key={g.group || "inicio"} className="flex shrink-0 flex-col gap-1">
                {g.group && (
                  <p className="hidden px-2 pt-2 text-caption font-medium uppercase tracking-wide text-text-muted lg:block">
                    {g.group}
                  </p>
                )}
                <ul className="flex gap-1 lg:flex-col">
                  {g.items.map((n) => {
                    const active = isActive(path, n.href);
                    const Icon = n.icon;
                    return (
                      <li key={n.href}>
                        <Link
                          href={n.href}
                          aria-current={active ? "page" : undefined}
                          className={cn(
                            "flex h-8 items-center gap-2 rounded-md px-2 text-body whitespace-nowrap transition-colors",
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
        </nav>
        {TOOLS.some((t) => links?.[t.key]) && (
          <nav aria-label="Herramientas" className="border-t border-border p-4">
            <p className="hidden pb-2 text-caption font-medium uppercase tracking-wide text-text-muted lg:block">Herramientas</p>
            <ul className="flex flex-wrap gap-x-4 gap-y-1 lg:flex-col lg:gap-1">
              {TOOLS.filter((t) => links?.[t.key]).map((t) => (
                <li key={t.key}>
                  <a
                    href={links![t.key]}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-caption text-text-muted hover:text-text"
                  >
                    {t.label}
                    <ExternalLink className="size-3" aria-hidden />
                    <span className="sr-only"> (se abre en otra pestaña)</span>
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        )}
        <div className="border-t border-border p-4">
          <p className="pb-2 text-caption font-medium uppercase tracking-wide text-text-muted" aria-hidden>
            Tema
          </p>
          <ThemeSwitch />
        </div>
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
