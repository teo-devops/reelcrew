"use client";
import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Caché compartida entre páginas, por clave. Con clave, dos componentes que piden lo mismo comparten
 * una sola petición en vuelo y, al volver a una página, se pinta el último dato al instante mientras
 * se refresca por detrás (stale-while-revalidate).
 */
const cache = new Map<string, { data: unknown; at: number }>();
const inflight = new Map<string, Promise<unknown>>();

function load<T>(key: string | undefined, fn: () => Promise<T>): Promise<T> {
  if (!key) return fn();
  const running = inflight.get(key);
  if (running) return running as Promise<T>;
  const p = fn()
    .then((data) => {
      cache.set(key, { data, at: Date.now() });
      return data;
    })
    .finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

/** Olvida lo guardado para las claves que empiezan por `prefix` (p.ej. tras decidir un gate). */
export function invalidate(prefix: string) {
  for (const k of cache.keys()) if (k.startsWith(prefix)) cache.delete(k);
}

export interface UseApiOptions {
  /** Clave de caché: comparte el dato entre componentes y páginas. */
  key?: string;
  /** Refresca cada N ms mientras la pestaña está visible. */
  pollMs?: number;
  /** Refresca al volver a la pestaña (por defecto sí). */
  refetchOnFocus?: boolean;
}

/**
 * Carga de datos con estado de carga, error y reintento.
 * Un refresco en segundo plano no vuelve a `loading` si ya hay datos, y solo gana la respuesta más
 * reciente: una lenta que llega tarde no pisa a otra más nueva.
 */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = [], opts: UseApiOptions = {}) {
  const { key, pollMs, refetchOnFocus = true } = opts;
  const cached = key ? (cache.get(key)?.data as T | undefined) : undefined;
  const [data, setData] = useState<T | undefined>(cached);
  const [error, setError] = useState<Error | undefined>();
  const [loading, setLoading] = useState(cached === undefined);
  const seq = useRef(0);
  const alive = useRef(true);

  const run = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    setError(undefined);
    try {
      const d = await load(key, fn);
      if (alive.current && mine === seq.current) setData(d);
    } catch (e) {
      if (alive.current && mine === seq.current) setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      if (alive.current && mine === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ...deps]);

  useEffect(() => {
    alive.current = true;
    void run();
    return () => {
      alive.current = false;
    };
  }, [run]);

  useEffect(() => {
    if (!pollMs) return;
    const t = setInterval(() => {
      if (document.visibilityState === "visible") void run();
    }, pollMs);
    return () => clearInterval(t);
  }, [run, pollMs]);

  useEffect(() => {
    if (!refetchOnFocus) return;
    const onVisible = () => {
      if (document.visibilityState === "visible") void run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [run, refetchOnFocus]);

  return { data, error, loading, retry: run, setData };
}
