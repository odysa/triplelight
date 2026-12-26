"""Positive controls. The ID order is part of the data, including within each block."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Control:
    label: str
    edges: tuple[tuple[int, int], ...]
    sources: tuple[int, ...]
    targets: tuple[int, ...]
    rounds: tuple[int, int, int]  # raw, immediate, guarded


def alias_control(k: int) -> Control:
    """The four-cell alias control. All source and target weights are one."""
    if k < 2:
        raise ValueError("k must be at least two")
    w, z, t, u, s, r = 1, k, 2 * k - 1, 2 * k, 4 * k - 3, 4 * k - 2
    a, b = range(2, z), range(z + 1, t)
    c, d = range(u + 1, 3 * k - 1), range(3 * k - 1, s)
    edges = [(s, v) for v in (z, *b, t, u)]
    edges += [(r, v) for v in (w, *a, z, t, u)]
    edges += [(w, u), (t, w), (u, z), (u, t)]
    for ai, bi, ci, di in zip(a, b, c, d, strict=True):
        edges.extend(((ci, ai), (ci, z), (ci, bi), (ci, t), (di, bi), (di, u)))
    if len(set(edges)) != len(edges) or len(edges) != 8 * k - 5:
        raise ValueError("alias edges")
    return Control(f"alias-{k}", tuple(sorted(edges)), (s, r), (t, u), (k + 2, 2 * k + 1, k + 2))


def hub_control(k: int) -> Control:
    """All sources have one common successor and all targets have one common predecessor."""
    if k < 2:
        raise ValueError("k must be at least two")
    h = k + 1
    sources, targets = tuple(range(1, h)), tuple(range(h + 1, 2 * k + 2))
    edges = tuple((v, h) for v in sources) + tuple((h, v) for v in targets)
    return Control(f"hub-{k}", edges, sources, targets, (2 * k - 1, 1, 1))
