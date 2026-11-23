"use client";
import { Background, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo } from "react";
import { STATUS_LABEL } from "@/lib/format";
import type { TaskSpec, TaskStatus } from "@/lib/types";
import { StatusBadge } from "./status-badge";

type TaskNodeData = { task: TaskSpec; status: TaskStatus };
// Geometría del grafo (constantes con nombre: el theme no tiene medidas de grafos). Múltiplos de 4.
const COL = 220; // ancho de columna (oleada)
const ROW = 88; // alto de fila
const PAD = 48; // margen vertical del lienzo
const GRID = 16; // paso de la rejilla de fondo

/** Oleadas: cada tarea va a la columna siguiente a la más tardía de la que depende. */
function waves(tasks: TaskSpec[]): Record<string, number> {
  const level: Record<string, number> = {};
  const byId = Object.fromEntries(tasks.map((t) => [t.id, t]));
  const visit = (id: string, seen: Set<string>): number => {
    if (level[id] !== undefined) return level[id];
    if (seen.has(id)) return 0;
    seen.add(id);
    const deps = byId[id]?.depends_on.filter((d) => byId[d]) ?? [];
    level[id] = deps.length ? Math.max(...deps.map((d) => visit(d, seen))) + 1 : 0;
    return level[id];
  };
  tasks.forEach((t) => visit(t.id, new Set()));
  return level;
}

function TaskNode({ data }: NodeProps<Node<TaskNodeData>>) {
  return (
    <div className="flex w-48 flex-col gap-1 rounded-md border border-border bg-surface p-2">
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <span className="truncate font-mono text-caption text-text" title={data.task.id}>
        {data.task.id}
      </span>
      <span className="truncate text-caption text-text-muted">{data.task.role}</span>
      <StatusBadge status={data.status} className="self-start" />
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}
const nodeTypes = { task: TaskNode };

/** Grafo de tareas de un entregable, solo lectura. Lista equivalente para lectores de pantalla. */
export function TaskDag({ tasks, statuses, label }: { tasks: TaskSpec[]; statuses: Record<string, TaskStatus>; label: string }) {
  const { nodes, edges, height } = useMemo(() => {
    const lv = waves(tasks);
    const perCol: Record<number, number> = {};
    const nodes: Node<TaskNodeData>[] = tasks.map((t) => {
      const c = lv[t.id] ?? 0;
      const r = (perCol[c] = (perCol[c] ?? -1) + 1);
      return {
        id: t.id,
        type: "task",
        position: { x: c * COL, y: r * ROW },
        data: { task: t, status: statuses[t.id] ?? "pending" },
        draggable: false,
        selectable: false,
      };
    });
    const edges: Edge[] = tasks.flatMap((t) =>
      t.depends_on.map((d) => ({ id: `${d}->${t.id}`, source: d, target: t.id, markerEnd: { type: MarkerType.ArrowClosed } })),
    );
    const rows = Math.max(1, ...Object.values(perCol).map((n) => n + 1));
    return { nodes, edges, height: rows * ROW + PAD };
  }, [tasks, statuses]);

  return (
    <div>
      <div aria-hidden className="w-full overflow-hidden rounded-md border border-border bg-surface-muted" style={{ height }}>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          panOnDrag={false}
          zoomOnScroll={false}
          zoomOnPinch={false}
          zoomOnDoubleClick={false}
          preventScrolling={false}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={GRID} />
        </ReactFlow>
      </div>
      <ol className="sr-only" aria-label={label}>
        {tasks.map((t) => (
          <li key={t.id}>
            {t.id} ({t.role}): {STATUS_LABEL[statuses[t.id] ?? "pending"]}
            {t.depends_on.length ? `, después de ${t.depends_on.join(", ")}` : ""}
          </li>
        ))}
      </ol>
    </div>
  );
}
