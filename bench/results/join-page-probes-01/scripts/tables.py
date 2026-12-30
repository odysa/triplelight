"""Recompute arithmetic in the payload and work tables from the checked results."""

from collections import Counter
from fractions import Fraction as F
from json import dumps, loads
from math import ceil, comb
from pathlib import Path

source = Path(__file__).resolve().parent.parent / "expected"


def main():
    bounds = loads((source / "bounds.json").read_text())
    terms = [None] + [
        F(8 * q - (comb(q, q // 2) ** 8 - 1).bit_length(), 8) for q in range(1, 4097)
    ]
    summary = Counter()

    def slot(x, y):
        return (x + y - 1) // y

    for data in bounds["checkpoints"] + bounds["grouped"]:
        n, L, h, b = [data[k] for k in ("n", "length", "h", "b")]
        A = 3 * n - L + 1
        M = 4 * n
        full = 2 * n * M + n - L + 1
        costs = []
        for left in range(0, n, h):
            right = min(n, left + h)
            costs.extend(slot(min(i + 1 - left, right - i), b) for i in range(left, right))
        assert data["worst"] == max(costs)
        mean = F((2 * M * sum(costs) - (L - 1) * costs[0]), full)
        assert mean == F(data["mean_exact"])
        k, w = slot(n, h), h.bit_length()
        used = {
            "ideal": k * w,
            "packed": 128 * slot(k, 64 // w),
            "compact": 8 * slot(k * w, 8)
            if k * w <= 64
            else 64 * slot(k, (64 - n.bit_length()) // w),
        }
        for kind, s in used.items():
            receipt = data[kind]
            assert receipt["bits"] == s
            # Check the values at the listed maximizers directly.
            q = receipt["worst_block"]
            if q:
                t = F(q, b) * (1 - F(s, (n // q) * terms[q]))
                assert ceil(t) == receipt["worst"]
            else:
                assert receipt["worst"] == 0
            q = receipt["mean_block"]
            if q:
                term = n - q - q * s / terms[q]
                lower = F(A * q, b * full) * (max(0, term) + max(0, term + 1))
                assert lower == F(receipt["mean_exact"])
            else:
                assert receipt["mean_exact"] == "0"
            summary["codec_bounds"] += 1

    trials = loads((source / "check.json").read_text())
    for key, data in trials["small"].items():
        n = int(key)
        for name, length, widths in [("B", 8 * n * n + n, n), ("C", 2 * n, n + 1)]:
            pages = rows = 0
            for L in range(1, n + 1):
                cases = (1 << n) * (length - L + 1) * widths
                pages += cases
                rows += cases * L
            for side in ("slot", "posting"):
                assert (
                    data[name + "_pages_" + side] == pages
                    and data[name + "_rows_" + side] == rows
                )
            summary[name + "_pages_per_side"] += pages
            summary[name + "_rows_per_side"] += rows
        assert data["one_bit_flips"] == n * (1 << n)
    summary["large_samples"] = sum(d["samples"] for d in trials["large"]["pages"])
    for key, data in loads((source / "selfjoin.json").read_text()).items():
        n = int(key)
        count = sum((16 * n * n + 5 * n - L + 1) * n * (1 << n) for L in range(1, n + 1))
        assert count == data["pages_slot"] == data["pages_posting"]
        summary["self_pages_per_side"] += count
    print(dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    assert __debug__
    main()
