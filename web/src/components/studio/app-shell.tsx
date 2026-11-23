"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Campañas" },
  { href: "/campaigns/new", label: "Nueva campaña" },
];
const TOOLS: { key: "temporal" | "langfuse" | "lakefs" | "kitsu"; label: string }[] = [
  { key: "temporal", label: "Temporal" },
  { key: "langfuse", label: "Langfuse" },
  { key: "lakefs", label: "lakeFS" },
  { key: "kitsu", label: "Kitsu" },
];

/**
 * Marco de todas las páginas: cabecera con navegación y enlaces a las otras herramientas,
 * y `main` como región de contenido. `aside` opcional: columna lateral (p.ej. actividad en vivo).
 */
export function AppShell({ children, aside }: { children: React.ReactNode; aside?: React.ReactNode }) {
  const path = usePathname();
  const { data: links } = useApi(api.links);
  return (
    <div className="min-h-screen">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex h-14 max-w-(--layout-max) items-center gap-8 px-6">
          <Link href="/" className="font-medium text-text">
            Studio · Revisión
          </Link>
          <nav aria-label="Principal">
            <ul className="flex gap-1">
              {NAV.map((n) => {
                const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
                return (
                  <li key={n.href}>
                    <Link
                      href={n.href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "inline-flex h-8 items-center rounded-md px-3 text-body",
                        active ? "bg-surface-muted font-medium text-text" : "text-text-muted hover:text-text",
                      )}
                    >
                      {n.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          <nav aria-label="Herramientas" className="ml-auto">
            <ul className="flex gap-4">
              {TOOLS.filter((t) => links?.[t.key]).map((t) => (
                <li key={t.key}>
                  <a href={links![t.key]} target="_blank" rel="noreferrer" className="text-caption text-text-muted hover:text-text">
                    {t.label}
                    <span className="sr-only"> (se abre en otra pestaña)</span>
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </div>
      </header>
      <div className={cn("mx-auto max-w-(--layout-max) px-6 py-8", aside && "grid gap-8 lg:grid-cols-[minmax(0,1fr)_var(--layout-aside)]")}>
        <main className="flex min-w-0 flex-col gap-8">{children}</main>
        {aside && <aside className="min-w-0">{aside}</aside>}
      </div>
    </div>
  );
}
