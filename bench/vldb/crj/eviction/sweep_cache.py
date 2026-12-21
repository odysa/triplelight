"""Replay the threshold-sweep adversary with three physical realizations."""
from hashlib import sha256
from itertools import chain
import json

from ..oracle.cut import Certificate
from .cache_checks import run


def _core(n):
    m = 2 * n + 1
    for j in range(m):
        yield from ((i, j) for i in range(j, m))

    # Each round maps a contiguous interval to its endpoint, then rotates
    # that interval so the next pass sees the updated permutation.
    left = list(range(m - 1, -1, -1))
    right = left.copy()
    spans = [(n - 1, n + 1, n - 1, n + 1)]
    spans.extend((j, j + 2, j, j + 1) for j in range(n - 2, 1, -1))
    spans.extend(((1, 3, 0, 2), (0, 2, 1, n + 2)))
    for start in range(0, n, 2):
        for a, b, c, d in spans:
            u, v, w, x = a + start, b + start, c + start, d + start
            for i in range(m):
                yield left[i], right[u if u <= i <= v else i]
            right.insert(v, right.pop(u))
            for i in reversed(range(m)):
                yield left[x if w <= i <= x else i], right[i]
            left.insert(w, left.pop(x))


def _tail(n):
    m = 2 * n + 1
    for i in range(n):
        yield i, m + i
    for i in range(n):
        yield m + i, n + 1 + i


def _expand(edges, copies):
    return [(copies * s + c, copies * t + c) for s, t in edges for c in range(copies)]


def _offline(rows, n, copies, h):
    """A calendar costing r(m+n) after the tail, plus an equal matching."""
    m = 2 * n + 1
    anchors = [{i * copies + c for i in range(n) for c in range(copies)},
               {j * copies + c for j in range(n + 1, m) for c in range(copies)}]
    if sum(map(len, anchors)) > h:
        raise ArithmeticError("anchors do not fit")
    size = copies * m * (m + 1) // 2
    # In the triangle, load the current target. Keep it iff an anchor.
    # After the triangle, hold all reverse and forward anchors.
    targets = [j for _, j in rows[:size]]
    # Copies interleave within a block, so retain all its r targets together.
    if [j // copies for j in targets] != sorted(j // copies for j in targets) or copies > h:
        raise ArithmeticError("unordered triangle or insufficient capacity")
    if any(i not in anchors[0] and j not in anchors[1] for i, j in rows[size:]):
        raise ArithmeticError("uncovered suffix")
    cost = len(set(targets)) + len(anchors[0])
    matching = _expand(chain(((n + i, i) for i in range(n + 1)), _tail(n)), copies)
    if (len(set(matching) & set(rows)) != cost or len({s for s, _ in matching}) != cost
            or len({t for _, t in matching}) != cost):
        raise ArithmeticError("missing offline matching")
    return cost


def replay(n, scale):
    if n < 4 or n % 2 or scale < 0:
        raise ValueError("expected even n >= 4 and nonnegative scale")
    m = 2 * n + 1
    r = 1 + scale * (m + 2)
    k, h = r * (m + 1) - 1, r * (m - 1) + 2 * scale
    tri = m * (m + 1) // 2
    expected = r * tri + (r - 1) * m + n * n * ((2 * r - 1) * m - 1) + int(r > 1)
    prefix = _expand(_core(n), r)
    rows = prefix + _expand(_tail(n), r)
    optimum = _offline(rows, n, r, h)
    if len(prefix) != r * (tri + n * n * m) or optimum != r * (m + n):
        raise ArithmeticError("wrong family or calendar")
    certs = dict.fromkeys(rows, Certificate.witnesses(1, 1))
    result = dict(n=n, scale=scale, copies=r, k=k, h=h, optimum=optimum)
    for name, queries in (("core", prefix), ("certified", rows)):
        truth = [False] * len(queries)
        stats = {mode: run(queries, certs, truth, k, h, independent=True, mode=mode)
                 for mode in ("defer", "retain", "bypass")}
        eager = stats["retain"]["virtual"]
        if eager != stats["defer"]["virtual"] or eager["events"] < expected:
            raise ArithmeticError("trajectory changed or claimed lower bound missed")
        if name == "core" and eager["events"] != expected:
            raise ArithmeticError("eager formula differs")
        if name == "certified" and any(s["physical"]["events"] < optimum for s in stats.values()):
            raise ArithmeticError("impossible cost below exact optimum")
        raw = json.dumps(queries, separators=(",", ":")).encode()
        result[name] = dict(rows=len(queries), distinct=len(set(queries)),
                            sha256=sha256(raw).hexdigest(), stats=stats)
    return result


if __name__ == "__main__":
    for n in (4, 6, 8, 10, 12, 16, 24, 32):
        scales = (0, 1, 2) if n <= 8 else (0, 1) if n == 12 else (0,)
        for scale in scales:
            print(json.dumps(replay(n, scale), separators=(",", ":"), sort_keys=True), flush=True)
