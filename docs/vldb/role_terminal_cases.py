"""Generate two fixed cap-separation tests from the graph alone."""

from argparse import ArgumentParser
import json
from pathlib import Path

from .role_costs import require
from .role_guard_cases import packet, write
from .role_prices import digest


CASES = (("empty", 128, 128, False), ("positive", 127, 128, True))


def fixture(n, m, positive):
    require(n >= 2 and m >= 1 and n+int(positive) <= 128, "invalid rank budget")
    left = [[s, 1] for s in range(1, n+1)]
    right = [[t, 1] for t in range(n+1, 2*n+1)]
    rows = [(s, 0, u) for s, _ in left for u in range(2*n+1, 2*n+m+1)]
    rows += [(v, 0, t) for t, _ in right for v in range(2*n+m+1, 2*n+2*m+1)]
    rows += [(x, 1, x) for x in range(1, 2*n+2*m+1)]
    if positive:
        right.append([2*n+m, 2])
    rows.sort()
    return rows, packet(rows, left, right)


def prices(n, m, positive):
    extra = int(positive)
    setup = 4*(2*n+extra)
    opened = 2*(3*m+3)+extra
    total = setup+opened
    return dict(mass=2*n*extra, pairs=n*extra, events=[n*(2*m+1)]*2, ends=2*n*(m+1),
                old=total+(n-1)*(2*m+2), released=total+n-1)


def save(directory):
    directory.mkdir()
    result = {}
    for name, n, m, extra in CASES:
        rows, item = fixture(n, m, extra)
        here = directory/name
        here.mkdir()
        write(rows, here/"rows.bin")
        (here/"packet.json").write_text(json.dumps(item, sort_keys=True, indent=2)+"\n")
        fees = prices(n, m, extra)
        require((item["positive"], item["pairs"]) == (fees["mass"], fees["pairs"]), "BFS mismatch")
        result[name] = dict(prices=fees, files={p.name: digest(p.read_bytes()) for p in here.iterdir()})
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    print(json.dumps(save(p.parse_args().directory), sort_keys=True, indent=2))
