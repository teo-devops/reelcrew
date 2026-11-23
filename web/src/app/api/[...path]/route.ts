/**
 * Proxy del navegador a la API de studio (mismo origen: sin CORS ni URLs internas en el cliente).
 * También reenvía el stream SSE de actividad tal cual.
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
const API = process.env.STUDIO_API_URL ?? "http://localhost:8080";

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = `${API}/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers();
  for (const h of ["content-type", "accept", "x-studio-user"]) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  const res = await fetch(url, {
    method: req.method,
    headers,
    body: req.method === "GET" || req.method === "HEAD" ? undefined : await req.text(),
    cache: "no-store",
    signal: req.signal,
  });
  const out = new Headers();
  for (const h of ["content-type", "cache-control"]) {
    const v = res.headers.get(h);
    if (v) out.set(h, v);
  }
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as GET, proxy as POST };
