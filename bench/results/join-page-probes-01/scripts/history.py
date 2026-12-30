"""Check the unique earlier outputs against the final run and the old sampling rule."""

import json
from fractions import Fraction
from pathlib import Path

from bounds import costs
from family import Domain, Index, Packed, Read, page_b

ROOT = Path(__file__).resolve().parent.parent / "expected"


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def bounds_receipts():
    current = read("bounds.json")
    # Both preliminary results rounded c(q) down to eighths even for
    # the one prescribed query. Recover that exact weaker rule.
    for row in current["one_query"]:
        q = max(j for j, v in enumerate(costs(4096)) if v <= 8 * row["s"])
        row["lower"] = 4096 - q
    assert current == read("history/bounds.02.json")
    # The original comparison priced the two-word layout alone.
    current["checkpoints"] = [r for r in current["checkpoints"] if r["n"] != 16]
    for row in current["checkpoints"] + current["grouped"]:
        del row["compact"]
        if row["b"] == 1:
            unknown = max(0, row["n"] - row["packed"]["bits"])
            row["direct_worst_at_equal_bits"] = unknown
            row["direct_strip_mean_at_equal_bits"] = str(Fraction(unknown, 2))
    assert current == read("history/bounds.01.json")


def original_sample():
    current = read("check.json")
    n = current["large"]["n"]
    d = Domain(n)
    x = tuple(int((j * 104729 + 13) % 10007 % 7 < 3) for j in range(n))
    index = Index(d, x)
    marker = index.postings[d.marker]
    prefix = [0]
    for bit in x + tuple(1 - v for v in x):
        prefix.append(prefix[-1] + bit)
    for row in current["large"]["pages"]:
        h = row["h"]
        advice = Packed(n, h, Packed.encode(x, h))
        samples = peak = 0
        for length in (1, 127, n):
            for mode in ("slot", "posting"):
                for pair in sorted(
                    {0, 1, h - 1, min(h, n - 1), n - 1, n, n + 1, 2 * n - 2, 2 * n - 1}
                ):
                    for a in (n, d.M - length):
                        reader = Read(index, mode)
                        got = page_b(d, pair * d.M + a, length, advice, reader)
                        first = a - prefix[pair + 1]
                        expected = index.inner[d.b, d.marker][first : first + length]
                        assert got == tuple((marker[pair], d.marker, v) for v in expected)
                        samples += 1
                        peak = max(peak, reader.count)
        row.update(samples=samples, observed_peak=peak)
    assert current == read("history/check.01.json")


if __name__ == "__main__":
    assert __debug__
    bounds_receipts()
    original_sample()
    print("three historical outputs passed")
