"""Validación y planificación de grafos de tareas (puro, determinista, testeable).

Un mismo fin (el brief) se descompone en N grafos independientes (uno por entregable).
Dentro de cada grafo, las tareas sin dependencias entre sí se ejecutan en paralelo.
"""

from __future__ import annotations

from studio.models import Role, TaskGraph, TaskSpec


class InvalidGraph(ValueError):
    pass


def validate(graph: TaskGraph) -> None:
    ids = [t.id for t in graph.tasks]
    if len(ids) != len(set(ids)):
        raise InvalidGraph(f"{graph.deliverable_id}: ids de tarea duplicados")
    known = set(ids)
    for t in graph.tasks:
        Role(t.role)  # rol válido
        missing = set(t.depends_on) - known
        if missing:
            raise InvalidGraph(f"{t.id}: depende de tareas inexistentes {sorted(missing)}")
    topo_order(graph)  # lanza si hay ciclos


def topo_order(graph: TaskGraph) -> list[list[str]]:
    """Devuelve 'oleadas' de tareas paralelizables (Kahn por niveles)."""
    deps = {t.id: set(t.depends_on) for t in graph.tasks}
    waves: list[list[str]] = []
    done: set[str] = set()
    while len(done) < len(deps):
        wave = sorted(tid for tid, d in deps.items() if tid not in done and d <= done)
        if not wave:
            raise InvalidGraph(f"{graph.deliverable_id}: ciclo detectado en {sorted(set(deps) - done)}")
        waves.append(wave)
        done.update(wave)
    return waves


def ready(graph: TaskGraph, done: set[str], running: set[str]) -> list[TaskSpec]:
    return [t for t in graph.tasks
            if t.id not in done and t.id not in running and set(t.depends_on) <= done]


def leaves(graph: TaskGraph) -> list[TaskSpec]:
    depended = {d for t in graph.tasks for d in t.depends_on}
    return [t for t in graph.tasks if t.id not in depended]
