"""Address-level bridge for the selected 57 witnesses, not the full workload."""
import argparse
from collections import Counter
import csv
from itertools import accumulate
import json
from pathlib import Path
import sys


def reference(path):
    if path is None:
        return ()
    # Optional independent implementation. All mandatory checks work
    # without the sibling directory.
    sys.path.insert(0, str(path.resolve(strict=True)))
    from model import solve_with_margins
    from interval import Certificate
    from general import General
    s = solve_with_margins(3, [((0, 3),), ((0, 3),)], [2, 2], [1, 2, 1])
    return (Certificate(s), General(s))


def cuts(w, word):
    return tuple(accumulate((w[int(k)] for k in word), initial=0))


def summarize(witnesses, proof=None, ordinal=None):
    by_pair = {}
    algorithms = reference(proof)
    if ordinal is not None:
        sys.path.insert(0, str(ordinal.resolve(strict=True)))
        from ordinal import split_runs, window
    with witnesses.open(encoding="ascii") as stream:
        rows = csv.reader(stream, delimiter="\t")
        next(rows)
        for p, _, word, *values in rows:
            if word not in ("0112", "1201"):
                raise ValueError("unexpected displacement assignment")
            for i, q in enumerate(("106", "279")):
                weights = tuple(map(int, values[i::2]))
                a, b = cuts(weights, "0112"), cuts(weights, "1201")
                if a[2] != b[2] or a[4] != b[4]:
                    raise ValueError("row totals changed")
                fixed = tuple(u if u == v else None for u, v in zip(a, b, strict=True))
                minima = tuple(min(u, v) for u, v in zip(
                    (weights[int(x)] for x in "0112"), (weights[int(x)] for x in "1201"), strict=True))
                if ordinal is not None:
                    for witness in (((0, 1), (1, 2)), ((1, 2), (0, 1))):
                        gap = split_runs(weights, witness)
                        for slot, minimum in enumerate(minima):
                            start = fixed[slot]
                            expected = None if start is None else (start, start + minimum)
                            if window(gap, slot) != expected:
                                raise ValueError("single-slot certificate differs")
                for algorithm in algorithms:
                    observed, cert, low = algorithm.price(weights)
                    if observed not in (a, b) or fixed != cert or minima != low:
                        raise ValueError("sibling certificate differs")
                # For identical starting cuts the two realizations agree
                # on the first min(degree) addresses within that slot.
                known = sum(minima[j] for j in range(4) if fixed[j] is not None)
                record = by_pair.setdefault(f"{p}-{q}", Counter())
                record.update(blocks=1, positive_blocks=int(a[-1] != 0), mass=a[-1],
                              fixed_addresses=known, ambiguous_addresses=a[-1]-known)
    return by_pair


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof", type=Path, help="optional local sibling certificate directory")
    parser.add_argument("--ordinal", type=Path, help="optional independent single-slot verifier")
    args = parser.parse_args()
    result = summarize(Path(__file__).with_name("displacements.tsv"), args.proof, args.ordinal)
    print(json.dumps(result, sort_keys=True, indent=2))
