"use client";
import { Download } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorState } from "@/components/studio/states";
import { useWho, WhoField } from "@/components/studio/who-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { FileDrop } from "@/components/ui/file-drop";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { saveImportDraft } from "./draft-store";

type Source = "dtcg" | "url" | "figma";

/**
 * Importar una marca: un fichero de W3C Design Tokens (DTCG / Tokens Studio / Style Dictionary), una URL
 * pública (tokens.json o una web) o variables de Figma. Devuelve una propuesta que se completa en el editor.
 */
export function ImportDialog() {
  const router = useRouter();
  const who = useWho();
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState<Source>("dtcg");
  const [files, setFiles] = useState<File[]>([]);
  const [url, setUrl] = useState("");
  const [figmaUrl, setFigmaUrl] = useState("");
  const [figmaToken, setFigmaToken] = useState("");
  const [figmaJson, setFigmaJson] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();

  const run = async () => {
    if (!who.commit()) return setFailure("Indica tu nombre: queda en el historial");
    setBusy(true);
    setFailure(undefined);
    try {
      let res;
      if (source === "dtcg") {
        if (!files[0]) throw new Error("Elige un fichero de tokens (.json)");
        let doc: unknown;
        try {
          doc = JSON.parse(await files[0].text());
        } catch {
          throw new Error(`${files[0].name} no es un JSON válido`);
        }
        res = await api.importBrand({ source, doc });
      } else if (source === "url") {
        if (!/^https:\/\//.test(url.trim())) throw new Error("La URL debe empezar por https://");
        res = await api.importBrand({ source, url: url.trim() });
      } else {
        let doc: unknown;
        if (figmaJson.trim()) {
          try {
            doc = JSON.parse(figmaJson);
          } catch {
            throw new Error("El JSON pegado no es válido");
          }
        } else if (!figmaUrl.trim()) throw new Error("Pega la URL del fichero de Figma o su JSON de variables");
        res = await api.importBrand({ source, url: figmaUrl.trim(), figma_token: figmaToken.trim(), doc });
      }
      saveImportDraft(res);
      setOpen(false);
      router.push("/brand/new?from=import");
    } catch (e) {
      setFailure(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary">
          <Download className="size-4" aria-hidden />
          Importar
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Importar una marca"
        description="Se lee la fuente y se propone un kit: los roles que no se reconozcan los asignas tú en el editor antes de publicar. Nada se guarda hasta entonces."
      >
        <Tabs value={source} onValueChange={(v) => setSource(v as Source)}>
          <TabsList aria-label="Origen">
            <TabsTrigger value="dtcg">Fichero de tokens</TabsTrigger>
            <TabsTrigger value="url">URL</TabsTrigger>
            <TabsTrigger value="figma">Figma</TabsTrigger>
          </TabsList>
          <TabsContent value="dtcg">
            <Field label="Tokens" hint="W3C Design Tokens (DTCG), Tokens Studio o Style Dictionary v4. Máx. 2 MB.">
              {(a) => (
                <FileDrop
                  {...a}
                  files={files}
                  onChange={setFiles}
                  accept="application/json,.json"
                  maxBytes={2 * 1024 * 1024}
                  prompt="Arrastra el .tokens.json o elígelo"
                />
              )}
            </Field>
          </TabsContent>
          <TabsContent value="url">
            <Field
              label="URL pública"
              hint="Un tokens.json (p. ej. en GitHub raw) o la web de la marca: se extraen colores, tipografías y logos declarados. Solo https y hosts públicos."
            >
              {(a) => <Input {...a} type="url" inputMode="url" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />}
            </Field>
          </TabsContent>
          <TabsContent value="figma">
            <Field label="URL del fichero de Figma" hint="Lee sus variables con la API de Figma (requiere plan Enterprise).">
              {(a) => <Input {...a} type="url" placeholder="https://www.figma.com/design/…" value={figmaUrl} onChange={(e) => setFigmaUrl(e.target.value)} />}
            </Field>
            <Field label="Token personal de Figma" hint="Solo para esta lectura; no se guarda. Vacío = el configurado en el servidor.">
              {(a) => <Input {...a} type="password" autoComplete="off" value={figmaToken} onChange={(e) => setFigmaToken(e.target.value)} />}
            </Field>
            <Field label="…o pega el JSON de variables" hint="Exportado con un plugin de variables o Tokens Studio (sin plan Enterprise).">
              {(a) => <Textarea {...a} rows={4} className="font-mono text-caption" value={figmaJson} onChange={(e) => setFigmaJson(e.target.value)} />}
            </Field>
          </TabsContent>
        </Tabs>
        <WhoField who={who} />
        {failure && <ErrorState title="No se pudo importar" message={failure} />}
        <DialogFooter>
          <Button variant="secondary" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
          <Button onClick={() => void run()} disabled={busy}>
            {busy ? "Leyendo…" : "Leer y revisar"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
