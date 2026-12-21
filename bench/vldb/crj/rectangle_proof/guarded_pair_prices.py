"""Independent retained-prefix cuts for the positive padded family."""
from collections import Counter
import json

from ..oracle.cut import Certificate, minimum
from .guarded_graph import RoleGraph
from .guarded_pair_cases import padded


def _firsts(scene, side, term, s):
    marks = {}
    if scene.role(side, term) != term:
        raise ArithmeticError("a demanded root collapsed")
    for rank, (v, _, _) in enumerate(scene.stream(side, term), 1):
        s["events"] += 1
        if v is not None:
            marks.setdefault(v, rank)
    s["positive_marks"] += len(marks)
    return marks


def _corner(f, r, x, y, s, compare):
    # One true point dominates its north-east rectangle. All remaining
    # corners use either a strictly earlier forward or reverse mark.
    seed = None
    for v, i in f.items():
        if i > 4:
            break
        s["seed_probes"] += 1
        j = r.get(v)
        if j is not None and (seed is None or i+j < sum(seed)):
            seed = i, j
    if seed is None:
        raise ArithmeticError("expected a meeting on this fixture")
    points = [seed]
    for v, i in f.items():
        if i >= seed[0]:
            break
        s["earlier_probes"] += 1
        if (j := r.get(v)) is not None:
            points.append((i, j))
    for v, j in r.items():
        if j >= seed[1]:
            break
        s["earlier_probes"] += 1
        if (i := f.get(v)) is not None:
            points.append((i, j))
    s["direct_lookups"] += 2
    cert = Certificate.witnesses(f[y], r[x], points)
    s["corners"] += len(cert.points)
    s["shorter_scan"] += min(len(f), len(r))
    if compare:
        exact = Certificate.witnesses(f[y], r[x], ((f[v], r[v]) for v in f.keys() & r.keys()))
        if cert != exact:
            raise ArithmeticError("cut lost a corner")
        s["compared"] += 1
    return cert


def _price(n, k, mode):
    graph, left, right = padded(n, k)
    scene = RoleGraph(graph, mode)
    s = Counter()
    reverse = {t: _firsts(scene, 1, t, s) for t, _ in right}
    demands = {}
    for root, _ in left:
        f = _firsts(scene, 0, root, s)
        for t, r in reverse.items():
            demands[root, t] = _corner(f, r, root, t, s, n <= 32)
    optimum = minimum(demands)
    b = (n-1)//2
    if optimum.cost != 7*n+(k-1)*b:
        raise ArithmeticError(("wrong certificate price", n, k, mode, optimum))
    s.update(optimum=optimum.cost, forward=sum(optimum.forward.values()),
             reverse=sum(optimum.reverse.values()), demands=len(demands))
    return s


def rows():
    for n in (*range(4, 21), 32, 127, 256):
        for k in (range(1, n) if n <= 20 else (1, 2, 7)):
            raw = _price(n, k, "Raw")
            marked = _price(n, k, "Marks")
            yield dict(n=n, k=k, raw=raw, marks=marked,
                       paid=14*n+2*((n-1)//2)*(k-1)-2*k-6)


if __name__ == "__main__":
    for row in rows():
        print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
