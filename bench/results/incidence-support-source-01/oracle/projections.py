"""Check tiny expected bytes via triple sorting and grouping, independently of packing."""
import hashlib
import heapq
import itertools
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fixture import source


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sorted_degrees(graph, order, role):
    permutation = tuple('SPO'.index(c) for c in order)
    sorted_triples = sorted(tuple(row[i] for i in permutation) for row in graph)
    pairs = [(row[order.index(role)], row[order.index('P')]) for row in sorted_triples]
    if order[:2] != role+'P':
        pairs.sort()
    return [(pair, sum(1 for _ in rows)) for pair, rows in itertools.groupby(pairs)]


def dual(s, o):
    a = ((pair, 0, count) for pair, count in s)
    b = ((pair, 1, count) for pair, count in o)
    for pair, rows in itertools.groupby(heapq.merge(a, b), key=lambda row: row[0]):
        d = [0, 0]
        for _, side, count in rows:
            require(d[side] == 0 and count > 0, "expected a single positive degree")
            d[side] = count
        yield struct.pack('<QQII', *pair, *d)


def main():
    wanted = json.loads((ROOT/'expected.json').read_bytes())
    raw = sorted((s, p, o) for p, _, edges in source() for s, o in edges)
    graph = [row for row, _ in itertools.groupby(raw)]
    require(len(graph) == wanted['triples'] and len(raw) == len(graph)+1, "RDF set")
    for order in map(''.join, itertools.permutations('SPO')):
        s, o = (sorted_degrees(graph, order, side) for side in 'SO')
        for name, stream in (
            ('s.bin', (struct.pack('<QQ', *pair) for pair, _ in s)),
            ('o.bin', (struct.pack('<QQ', *pair) for pair, _ in o)),
            ('dual.bin', dual(s, o)),
        ):
            actual = hashlib.sha256(b''.join(stream)).hexdigest()
            require(actual == wanted['sha256'][name], order+' projection: '+name)
    print("six projections x three streams match the tiny fixture")


if __name__ == '__main__':
    main()
