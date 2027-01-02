"""Independent decimal sums, precision certificates and averages."""

from decimal import Decimal, getcontext
from fractions import Fraction
from pathlib import Path
import hashlib
import json
import sys

getcontext().prec = 100


def rounded(value):
    for s in range(28, -1, -1):
        m = round(value * 10**s)
        if abs(m) < 2**96:
            return Decimal(f"{m}e-{s}")
    raise ValueError(value)


def reference(path):
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == "a3b575f388d2adfc0d49472fd810a582aebcec55972059616bd94e5653315650"
    )
    data = {
        p: [[0, 0, Decimal(0), Decimal(0)] for _ in range(9)]
        for p in ["950", "1452", "93"]
    }
    with path.open() as source:
        for line in source:
            p, _, _, x = line.split()
            if x == "?":
                continue
            v = Decimal(x)
            s = max(0, -v.normalize().as_tuple().exponent)
            for i, t in enumerate(
                [
                    v < 0,
                    0 <= v < 1,
                    v == 1,
                    1 < v <= 100,
                    v > 100,
                    5 < v < 5,
                    -1 < v < 0,
                    v >= 0,
                    v < 1000000000,
                ]
            ):
                if t:
                    a = data[p][i]
                    a[0] += 1
                    a[1] = max(a[1], s)
                    a[2] += v
                    a[3] += abs(v)
    return {
        p: [
            dict(
                rows=n,
                scale=s,
                mass=int(m.scaleb(s)),
                SUM=str(total),
                AVG=str(rounded(Fraction(total) / (n or 1))),
            )
            for n, s, total, m in entries
        ]
        for p, entries in data.items()
    }


if __name__ == "__main__":
    print(json.dumps(reference(Path(sys.argv[1])), indent=2))
