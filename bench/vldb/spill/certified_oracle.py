"""Exhaustive output-capacity transitions at small integer payload widths."""
from collections import Counter
from functools import lru_cache


def check_width(d, big, small):
    p = d+big+small
    totals = Counter()

    def peak(old, new):
        first = old*p + big*new
        second = old*d+small*old+big*new+small*new
        return max(first, second, p*new)

    @lru_cache(None)
    def direct(old, room):
        return max((j for j in range(old+1, room//p+1) if peak(old, j) <= room),
                   default=old)

    @lru_cache(None)
    def reachable(old, room):
        # Full directed graph. Every admitted replacement is a possible
        # edge, and the next move may occur only at its full capacity.
        best = old
        for j in range(old+1, room//p+1):
            if peak(old, j) <= room:
                best = max(best, reachable(j, room))
        return best

    for start in range(10):
        for room in range(start*p, (start*4+5)*p):
            one = direct(start, room)
            if one != reachable(start, room):
                raise ValueError("multiple moves improved the direct bound")
            totals["terminal_states"] += 1
            old = start
            while old < one:
                step = min(direct(old, room), old+max(1, old))
                if step < one and peak(step, one) > room:
                    step = one
                if step <= old or peak(old, step) > room:
                    raise ValueError("unreachable terminal step")
                old = step
            if old != one:
                raise ValueError("terminal policy stranded reachable slots")
            a = start+max(1, start)
            if one <= a or peak(a, one) <= room:
                continue
            # The next partition may leave any space in [pb,H].
            # b coexists by construction. Vary both b and H rather
            # than choosing only one nominated suffix.
            for b in range(a+1, one+1):
                for high in range(b*p, peak(b, b+1)+p+1):
                    totals["intervals"] += 1
                    if peak(a, b+1) > max(room, high):
                        if reachable(a, room) > b or reachable(a, high) > b:
                            raise ValueError("the old plan can escape the cover")
                        totals["covered"] += 1
                        if peak(a, a+1) <= max(room, high):
                            totals["covered_despite_old_growth"] += 1
                    elif max(b*p, peak(a, b+1)) < peak(b, b+1) and high >= peak(a, b+1):
                        witness = max(b*p, peak(a, b+1))
                        if reachable(a, witness) <= b or reachable(b, witness) > b:
                            raise ValueError("invalid interval witness")
                        totals["separating_interval_witness"] += 1
    return totals


def grid():
    totals = Counter()
    for sizes in ((1, 3, 3), (3, 3, 3), (9, 3, 3), (2, 4, 1)):
        totals.update(check_width(*sizes))
    return dict(totals)
