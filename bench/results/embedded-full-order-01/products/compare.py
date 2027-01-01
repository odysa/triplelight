"""Recompute RDF term digests for derived COUNT(*), separate from SELECT *."""

from verify_products import lines, require
import csv
import hashlib
import math
import re
from collections import Counter
from pathlib import Path


def digest(n):
    term = f'"{n}"^^<http://www.w3.org/2001/XMLSchema#integer>'.encode()
    return hashlib.sha256(
        (14 << 60).to_bytes(8, "little") + len(term).to_bytes(8, "little") + term
    ).hexdigest()


def main(roles=False):
    counts = {i: int(v) for i, (_, v) in enumerate(lines("atoms.txt"), 1)}
    expected = {
        k: math.prod(counts[int(i)] for i in indices)
        for k, _, *indices in lines("factors.tsv")
    }
    modes = ("wide", "off", "new/off", "new/wide", "new/diagonal")
    if roles:
        modes = ("roles/batch0", "roles/roles0", "roles/roles1", "roles/batch1")
    for mode in modes:
        with open(mode + ".tsv") as f:
            data = list(csv.DictReader(f, delimiter="\t"))
        require([r["key"] for r in data] == list(expected), mode)
        err = Path(mode + ".err").read_text()
        require(re.findall(r"^request (\S+)$", err, re.M) == list(expected), mode)
        require(
            err.startswith(
                "degree-open\tsha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557\tedges=1253567798\t"
            ),
            mode,
        )
        (rss,) = re.findall(r"(\d+)  maximum resident set size", err)
        for r in data:
            k = r["key"]
            require(0 <= int(r["peak"]) <= 16 << 20 and int(r["ns"]) > 0, k)
            if r["state"] == "ok":
                require(r["rows"] == "1" and int(r["ns"]) <= 2000000000, k)
                require(digest(expected[k]) == r["sha256"], k)
            else:
                print(mode, k, r["state"], expected[k])
        ms = sorted(int(r["ns"]) / 1e6 for r in data if r["state"] == "ok")
        print(
            mode,
            dict(sorted(Counter(r["state"] for r in data).items())),
            round(sum(int(r["ns"]) for r in data) / 1e6, 3),
            [round(ms[math.ceil(q * len(ms)) - 1], 3) for q in (0.5, 0.95, 0.99)],
            rss,
        )
        if roles:
            (loop,) = [r for r in data if r["key"] == "multiple_bgps/270"]
            print("loop", loop["state"], loop["ns"], loop["peak"])


if __name__ == "__main__":
    import sys

    main(roles=sys.argv[1:] == ["roles"])
