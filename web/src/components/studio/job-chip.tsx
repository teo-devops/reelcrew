"use client";
import Link from "next/link";
import { useEffect } from "react";
import { StatusBadge } from "@/components/studio/status-badge";
import { api } from "@/lib/api";
import { execLabel, execTone } from "@/lib/format";
import type { JobDetail } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const POLL_MS = 5_000;

/** Estado de un job en curso, con enlace a su detalle. Avisa una vez cuando termina (`onDone`). */
export function JobChip({ jobId, onDone }: { jobId: string; onDone?: (job: JobDetail) => void }) {
  const { data } = useApi(() => api.job(jobId), [jobId], { key: `job:${jobId}`, pollMs: POLL_MS });
  const finished = data && data.status !== "RUNNING";
  useEffect(() => {
    if (finished && data) onDone?.(data);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finished]);
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <StatusBadge status={execTone(data?.status ?? "RUNNING")}>{execLabel(data?.status ?? "RUNNING")}</StatusBadge>
      <Link href={`/jobs/${encodeURIComponent(jobId)}`} className="font-mono text-caption text-text-muted hover:text-text">
        {jobId}
      </Link>
    </span>
  );
}
