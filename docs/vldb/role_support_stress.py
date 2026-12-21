"""Generate the registered k=128 release stress profiles and unbounded-size packets."""

from collections import defaultdict, deque
from pathlib import Path
import json
import sys

from .role_costs import require
from .role_prices import digest
from .role_support import parse, run
from .role_support_family import graph, write


KINDS = ("support", "early", "end")
WIDTH = 128


def distances(rows, left, right):
    adj = defaultdict(list)
    for s, p, t in rows:
        if p == 0:
            adj[s].append(t)
    result = []
    for start in left:
        work = deque([(start, 0)])
        expanded = {start}
        found = {}
        while work:
            source, depth = work.popleft()
            for target in adj[source]:
                found.setdefault(target, depth + 1)
                if target not in expanded:
                    expanded.add(target)
                    work.append((target, depth + 1))
        result.append([found.get(x, 0) for x in right])
    return result


def fixture(kind):
    rows, x, y = graph(WIDTH, kind)
    lengths = distances(rows, x, y)
    count = sum(d > 0 for row in lengths for d in row)
    expected = {"support": 1, "early": 2 * WIDTH, "end": WIDTH}
    require(count == expected[kind], "unexpected positive count")
    return rows, dict(schema="ordered-positive-product-v1", rows=len(rows), predicate=0,
                      predicate_edges=sum(p == 0 for _, p, _ in rows), outer="left",
                      left=[[s, 1] for s in x], right=[[t, 1] for t in y],
                      distance=lengths, pairs=count, positive=count)


def freeze(binary, directory):
    pins = {}
    directory.mkdir()
    for kind in KINDS:
        out = directory / kind
        out.mkdir()
        rows, q = fixture(kind)
        path = out / "rows.bin"
        write(rows, path)
        prices = parse(run(binary, path, False, q))
        require(len(prices) == 30 and all(row["mass"] == q["positive"] for row in prices.values()),
                "simulator mass")
        cases = [dict(projection=m, policy=p, **prices[m, p]) for m, p in sorted(prices)]
        for name, data in (("packet.json", q), ("prices.json", cases)):
            (out / name).write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
        pins[kind] = {p.name: digest(p.read_bytes()) for p in sorted(out.iterdir())}
    return pins


if __name__ == "__main__":
    print(json.dumps(freeze(*map(Path, sys.argv[1:])), sort_keys=True, indent=2))
