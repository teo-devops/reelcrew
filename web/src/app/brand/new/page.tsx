"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AppShell } from "@/components/studio/app-shell";
import { PageHeader } from "@/components/studio/page-header";
import { LoadingState } from "@/components/studio/states";
import type { BrandImport } from "@/lib/types";
import { BrandEditor, initialFromImport, type EditorInitial } from "../brand-editor";
import { clearImportDraft, takeImportDraft } from "../draft-store";

function NewBrand() {
  const router = useRouter();
  const search = useSearchParams();
  const [state, setState] = useState<{ initial: EditorInitial; imported: BrandImport | null }>();

  useEffect(() => {
    const imp = search.get("from") === "import" ? takeImportDraft() : null;
    setState({ initial: imp ? initialFromImport(imp) : {}, imported: imp });
  }, [search]);

  return (
    <AppShell>
      <nav aria-label="Migas de pan" className="text-caption text-text-muted">
        <Link href="/brand" className="hover:text-text">
          Marca
        </Link>{" "}
        / nuevo kit
      </nav>
      <PageHeader
        eyebrow="Biblioteca"
        title={state?.imported ? "Revisar marca importada" : "Nuevo brand kit"}
        description="Al publicar se crea la versión 1 en el lago. Después, cada cambio es una versión nueva."
      />
      {state && (
        <BrandEditor
          mode="create"
          initial={state.initial}
          imported={state.imported}
          onPublished={(id) => {
            clearImportDraft();
            router.push(`/brand/${encodeURIComponent(id)}`);
          }}
        />
      )}
    </AppShell>
  );
}

/** useSearchParams necesita un límite de Suspense para el prerender. */
export default function NewBrandPage() {
  return (
    <Suspense fallback={<LoadingState rows={4} />}>
      <NewBrand />
    </Suspense>
  );
}
