"""Build or verify one complete rank-only Safe search table."""

import argparse
from pathlib import Path
import struct
import sys

from . import role_regret as model
from .role_costs import require
from .role_prices import digest
from .role_regret_study import Pool


SIZE = 88977
SHA256 = "5a7cf50cb361290d63cc6212bb320a7457e679a79cba5adf7a9ba12736b05f27"
ROOTS = 8001
HEAD = 2*ROOTS
NODE = struct.Struct("<BHH")


def spans():
    for n in range(3, 129):
        for m in range(3, n+1):
            yield n, m


def address(n, m):
    return 2*((n-3)*(n-2)//2+m-3)


def verify(payload):
    """Check every pointer, represented rank, comparison count and frozen byte."""
    require(len(payload) == SIZE, "length")
    require(NODE.unpack_from(payload, HEAD) == (0, 0, 0), "sentinel")
    reachable = {0}
    for n, m in spans():
        d, f = model.contracts(n, m, False)
        r = model.no_loss(d, f)
        require(r <= 2, "envelope")
        root, = struct.unpack_from("<H", payload, address(n, m))
        todo = [(root, 0, m, 1)]
        while todo:
            node, lo, hi, price = todo.pop()
            require((node != 0) == (lo != hi), "bad node")
            if not node:
                continue
            reachable.add(node)
            offset = HEAD+NODE.size*node
            require(offset+NODE.size <= SIZE, "out of bounds")
            step, left, right = NODE.unpack_from(payload, offset)
            i = lo+step
            require(i < hi and max(left, right) < node, "bad subtree")
            require(price <= min(d[i], f[i]+r), "missed deadline")
            todo.extend(((left, lo, i, price+1), (right, i+1, hi, price+1)))
    require(HEAD + NODE.size*len(reachable) == SIZE, "unused nodes")
    require(digest(payload) == SHA256, "wrong layout")


def generate():
    pool = Pool()
    for n, m in spans():
        _, plan = model.choose(n, m, False, True)
        pool.register(plan)
    payload = pool.encode()
    verify(payload)
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, help="verify an existing table instead of emitting it")
    args = parser.parse_args()
    if args.check is None:
        sys.stdout.buffer.write(generate())
    else:
        verify(args.check.read_bytes())
        print(SHA256)


if __name__ == "__main__":
    main()
