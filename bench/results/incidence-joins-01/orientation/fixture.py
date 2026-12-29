"""Optional tiny LE u64 RDF input for independent tests of the count. No engine."""

import argparse
from itertools import product
from pathlib import Path
from struct import Struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from families import obstruction, hub
from incidence import encode


def relations(support):
    covers = encode(support.arcs)
    return tuple({(a, b) for left, right in cover for a, b in product(left, right)}
                 for cover in covers)


def wire(rels):
    fmt = Struct("<QQQ")
    triples = ((4+3*a+i, 1+i, 4+3*b+(i+1) % 3)
               for i, pairs in enumerate(rels) for a, b in pairs)
    return b"".join(fmt.pack(*triple) for triple in sorted(triples))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=("core", "hub"))
    parser.add_argument("size", type=int, choices=range(2, 9))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    graph = obstruction(args.size)[0] if args.family == "core" else hub(args.size)
    data = wire(relations(graph))
    with args.output.open("xb") as stream:
        stream.write(data)
    print(f"P=1 Q=2 R=3 rows={len(data)//24} count={graph.direct()}")
