#!/usr/bin/env python3
"""Design-only search for two mirrored blocks with the least concentrated control weights."""
import argparse
from fractions import Fraction
from itertools import permutations
from pathlib import Path
import sys

from corpus_pack import POLICIES, encoded, require
from trials import schedule

ARMS = ("main", "disabled", *POLICIES)


def weights(first, second, control):
    """Return direct ratios' integer weights, or None where positive balancing is impossible."""
    require(len(first) == len(second) == len(set(first)) and set(first) == set(second)
            and control in first, "policy sets differ")
    result = {}
    square = [(2*i + 1 - 2*len(first))**2 for i in range(len(first))]
    for arm in first:
        if arm == control:
            continue
        a, b = (square[order.index(control)] - square[order.index(arm)] for order in (first, second))
        if a*b >= 0:
            result[arm] = None
        else:
            fraction = Fraction(abs(b), abs(a) + abs(b))
            result[arm] = [fraction.numerator, fraction.denominator - fraction.numerator]
    return result


def search(n):
    """Enumerate all second orders after fixing anonymous labels by first position."""
    require(2 <= n <= 8, "supported design size")
    squares = [(2*i + 1 - 2*n)**2 for i in range(n)]
    gaps = [[x-y for y in squares] for x in squares]
    valid, best = [0]*n, [None]*n
    tested = dual = 0
    best_dual = None
    for pos in permutations(range(n)):
        tested += 1
        feasible = []
        for r in range(n):
            # The gaps must reverse signs. Count valid assignments directly,
            # without presupposing the reference's second rank.
            ratios = []
            for j in range(n):
                if r == j:
                    continue
                x, y = gaps[r][j], gaps[pos[r]][pos[j]]
                if x*y >= 0:
                    break
                ratios.append(Fraction(max(abs(x), abs(y)), abs(x) + abs(y)))
            else:
                valid[r] += 1
                worst = max(ratios)
                feasible.append(worst)
                if best[r] is None or worst < best[r]:
                    best[r] = worst
        if len(feasible) >= 2:
            dual += 1
            pair = sorted(feasible)[1]
            if best_dual is None or pair < best_dual:
                best_dual = pair
    reflection = [max(Fraction(max(2*n-1-r-j, 1+r+j), 2*n) for j in range(n) if j != r) for r in range(n)]
    require(best == reflection and best_dual == sorted(reflection)[1], "reflection prediction disagrees")
    return dict(second_orders=tested, single_control_designs=n*tested, valid_by_first_position=valid,
                minimax_by_first_position=[r.as_integer_ratio() for r in best],
                orders_with_two_controls=dual, best_two_controls=best_dual.as_integer_ratio())


def protocol(first, second):
    return dict(first=first, second=second, direct={a: weights(first, second, a) for a in ARMS[:2]})


def report():
    blocks = list(schedule(ARMS, 2))
    n = len(ARMS)
    first, second = ([a for i, a in blocks if i == b][:n] for b in (0, 1))
    proposed = [*POLICIES[:3], "main", "disabled", *POLICIES[3:]]
    return dict(format="crj-mirror-balance-v1", launches=4*n, observed_design=protocol(first, second),
                proposed_design=protocol(proposed, proposed[::-1]), exhaustive=search(n))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    data = encoded(report())
    if args.verify:
        require(args.verify.read_bytes() == data, "mirror design audit drift")
    else:
        sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
