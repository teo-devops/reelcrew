/**
 * Proxy del navegador a la API de studio (mismo origen: sin CORS ni URLs internas en el cliente).
 * Reenvía el cuerpo como stream (subidas multipart incluidas) y el stream SSE de actividad tal cual.
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
const API = process.env.STUDIO_API_URL ?? "http://localhost:8080";

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = `${API}/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers();
  for (const h of ["content-type", "content-length", "accept", "x-studio-user"]) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  const hasBody = !["GET", "HEAD"].includes(req.method);
  const res = await fetch(url, {
    method: req.method,
    headers,
    body: hasBody ? req.body : undefined,
    // Necesario para reenviar un ReadableStream como cuerpo (Node fetch / undici)
    ...(hasBody ? ({ duplex: "half" } as { duplex: "half" }) : {}),
    cache: "no-store",
    signal: req.signal,
  });
  const out = new Headers();
  for (const h of ["content-type", "cache-control", "content-disposition"]) {
    const v = res.headers.get(h);
    if (v) out.set(h, v);
  }
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as DELETE, proxy as GET, proxy as PATCH, proxy as POST, proxy as PUT };
