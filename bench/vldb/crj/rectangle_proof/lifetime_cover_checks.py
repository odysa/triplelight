"""Validate terminal width by enumeration, chain links and incomparable witnesses."""
from collections import Counter
from itertools import combinations, product
import json
from random import Random

from .lifetime_chains import Chains, partners
from .lifetime_chains_checks import _ancestors, _partition, _need
from .lifetime_cover import cover


def _check(incoming, terminals, stats):
    reachable = _ancestors(incoming)
    best = len(_partition(reachable, terminals))
    tests = [None, best]+([best-1] if best > 1 else [])
    for limit in tests:
        ans = cover(incoming, terminals, cap=limit)
        cut = ans.antichain
        _need(set(cut) <= terminals and len(cut) == best, "width")
        _need(all(i not in reachable[j] and j not in reachable[i]
                  for i, j in combinations(cut, 2)), "obstruction")
        if limit is not None and limit < best:
            _need(not ans.chains, "false success")
            stats["rejections"] += 1
        else:
            _need(len(ans.chains) == best, "nonminimal cover")
            _need(set(Chains(incoming, ans.chains).terminal) == terminals, "bad cover")
            stats["partitions"] += 1
    stats["graphs"] += 1


def _small():
    sparse, general = Counter(), Counter()
    for mask in range(1, 1 << 9):
        cells = [divmod(i, 3) for i in range(9) if mask >> i & 1]
        incoming, ends = partners(cells)
        _check(incoming, set(ends.values()), sparse)
    for n in range(1, 6):
        edges = list(combinations(range(n), 2))
        for mask in range(1 << len(edges)):
            incoming = [[] for _ in range(n)]
            for j, (a, b) in enumerate(edges):
                if mask >> j & 1:
                    incoming[b].append(a)
            optional = sorted(set().union(*incoming))
            mandatory = set(range(n))-set(optional)
            for k in range(len(optional)+1):
                for pick in combinations(optional, k):
                    _check(incoming, mandatory.union(pick), general)
    random = Random(1849)
    extra = Counter()
    for n, rate in product(range(6, 13), (0.05, 0.2, 0.5, 0.9)):
        for _ in range(16):
            incoming = [[j for j in range(i) if random.random() < rate] for i in range(n)]
            candidates = set().union(*incoming)
            ends = {u for u in range(n) if u not in candidates or random.randrange(3) == 1}
            _check(incoming, ends, extra)
    return dict(sparse=sparse, general=general, random=extra)


def _control(kind, side, cap=None):
    if kind == "cyclic":
        cells = [(i, j) for i in range(side)
                 for j in (range(side-1) if i == side-1 else
                           sorted({(i-1) % side, (i+1) % side, side-1}))]
        graph, ends = partners(cells)
        terminals = set(ends.values())
        expected = 2
    elif kind == "missing":
        cells = [(i, j) for i in range(side) for j in range(side)
                 if (i, j) != (side-1, side//2)]
        graph, ends = partners(cells)
        terminals = set(ends.values())
        expected = 3
    elif kind == "shared":
        graph = [()]*side+[tuple(range(side))]+[(side,)]*side
        terminals = set(range(2*side+1))-{side}
        expected = side
    else:
        raise ValueError("unknown kind")
    tally = Counter()
    result = cover(graph, terminals, cap=cap, stats=tally)
    width = expected if cap is None else min(cap+1, expected)
    _need(len(result.antichain) == width, "large witness width")
    if cap is None or expected <= cap:
        d = Chains(graph, result.chains)
        _need(len(d.parts) == expected and set(d.terminal) == terminals, "large cover")
    else:
        _need(not result.chains, "cap miss")
    active = []
    cut = set(result.antichain)
    _need(len(cut) == width and cut <= terminals, "large terminal set")
    for i, prev in enumerate(graph):
        inherited = any(active[j] for j in prev)
        _need(i not in cut or not inherited, "large incomparable")
        active.append(inherited or i in cut)
    return dict(shape=kind, side=side, cap=cap, events=len(graph),
                edges=sum(map(len, graph)), terminals=len(terminals),
                certified=width, **tally)


if __name__ == "__main__":
    controls = [_control("cyclic", 8192), _control("missing", 64),
                _control("missing", 64, 2), _control("shared", 32),
                _control("shared", 4096, 2)]
    print(json.dumps(dict(**_small(), controls=controls), indent=2))
