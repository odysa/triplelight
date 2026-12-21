"""Apply retained-suffix materialization to the independently frozen height sweep."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .capture import read
from .materialize import Cache


SMALL = 128, 96
LARGE = 512, 448
MODES = ("retain", "bypass")


def run(rows, certs, truth, k, h, *, independent, mode):
    """Keep the height solver blind to the private clipped suffixes."""
    from .heights import Budget, serve
    from .height_checks import audit

    current = 0

    def probe(s, t, x, y):
        if x + y > k or rows[current] != (s, t):
            raise ArithmeticError("test outside the visible domain")
        # The overwhelmingly common two-point staircase needs no loop.
        points = certs[s, t].points
        if x >= points[-1][0] or y >= points[0][1]:
            return truth[current]
        for i in range(1, len(points) - 1):
            a, b = points[i]
            if x >= a and y >= b:
                return truth[current]
        return None

    cache = Cache(k, probe, lambda *_: None, mode, independent=independent)

    def test(s, t, x, y):
        nonlocal current
        result = cache.test(s, t, x, y)
        if result is None or mode == "retain":
            if result is not probe(s, t, x, y):
                raise ArithmeticError("invalid virtual failure or hidden surplus hit")
        if result is not None:
            current += 1
        return result

    output, stats = serve(rows, k, h, test, cache.resize)
    audit(Budget(k, h), stats, None)
    if stats.served != current or output != (None if stats.refused else truth):
        raise ArithmeticError("ordered answer differs")
    if cache.traffic.events > stats.events or cache.traffic.peak > k:
        raise ArithmeticError("physical charges exceeded virtual budget")
    return dict(k=k, h=h, mode=mode, virtual=asdict(stats), physical=asdict(cache.traffic))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("--subset", choices=("small", "large", "all"), default="all")
    args = parser.parse_args()
    for path in sorted(args.private.glob("*.jsonl.gz")):
        large = path.name.endswith("-143.jsonl.gz")
        if args.subset != "all" and large != (args.subset == "large"):
            continue
        header, rows, certs, truth = read(path)
        floor = max(min(x + y for x, y in cert.points) for cert in certs.values())
        for k, h in ((LARGE,) if large else (SMALL, LARGE)):
            if k > header["capacity"]:
                raise ValueError("clipped capacity exceeded")
            for mode in MODES:
                detail = run(rows, certs, truth, k, h, independent=header["strategy"] == "paired",
                             mode=mode)
                if (detail["virtual"]["refused"] and floor <= h
                        or not detail["virtual"]["refused"] and floor > k):
                    raise ArithmeticError("completion inconsistent with exact minimum cap")
                row = dict(query=header["id"], policy=header["strategy"],
                           profile_sha256=header["profile_sha256"], minimum=floor, **detail)
                print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
        del rows, certs, truth


if __name__ == "__main__":
    main()
