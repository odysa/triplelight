"""Independent reference for tiny positive-length reachability panels.

The Rust oracle uses a minimum cut. Here every forward prefix vector is
tested directly against the least reverse prefixes that suffice for it.
"""

from collections import defaultdict
from itertools import product
from typing import NamedTuple


class Trace(NamedTuple):
    degree: int
    end: int
    first: dict


def transcripts(edges, roots):
    adj = defaultdict(list)
    for x, y in sorted(edges):
        adj[x].append(y)
    for root in roots:
        queue = [root]
        arrivals = {}
        events = 0
        for x in queue:
            for y in adj[x]:
                events += 1
                if y not in arrivals:
                    arrivals[y] = events
                    if y != root:
                        queue.append(y)
            events += 1  # Final END reply for this row.
        yield root, Trace(len(adj[root]), events, arrivals)


def reverse_needed(s, t, forward, reverse):
    """Minimum paid reverse depth for every possible paid forward depth."""
    bound = reverse.first.get(s, reverse.end)
    needed = [bound] * (forward.end + 1)
    for v, depth in forward.first.items():
        needed[depth] = 0 if v == t else reverse.first.get(v, reverse.end)
    needed[-1] = 0
    for i in range(1, len(needed)):
        needed[i] = min(needed[i], needed[i - 1])
    return needed


def optimum(f, r, needs):
    # Only certificates sharing a target constrain the same reverse prefix.
    # All panels are Cartesian products plus duplicates. One entry per
    # distinct source/target is enough to price a certificate plan.
    if len(needs) != len(f) * len(r):
        raise ValueError("expected complete demand grid")
    best = sum(tape.end for tape in f.values())
    choices = [range(tape.end + 1) for tape in f.values()]
    for prefix in product(*choices):
        cost = sum(prefix)
        if cost >= best:
            continue
        for t in r:
            cost += max(needs[s, t][n] for s, n in zip(f, prefix, strict=True))
        best = min(best, cost)
    return best


def shared_work(pairs, f, r, needs, defer):
    paid = defaultdict(int)
    pending = set()
    for s, t in pairs:
        left, right = (0, s), (1, t)
        while paid[right] < needs[s, t][paid[left]]:
            if not defer:
                paid[left] += 1
                paid[right] += 1
                continue
            if left not in pending and right not in pending:
                pending.update((left, right))
            use_right = left not in pending or (right in pending and r[t].degree < f[s].degree)
            side = right if use_right else left
            pending.remove(side)
            paid[side] += 1
    return sum(paid.values())


def references(edges, pairs):
    f = dict(transcripts(edges, sorted({s for s, _ in pairs})))
    r = dict(transcripts(((y, x) for x, y in edges), sorted({t for _, t in pairs})))
    needs = {(s, t): reverse_needed(s, t, f[s], r[t]) for s, t in set(pairs)}

    def one_way(mode):
        paid = defaultdict(int)
        for s, t in needs:
            rev = mode == 1 or (mode == 2 and r[t].degree < f[s].degree)
            key = (rev, t if rev else s)
            tape = r[t] if rev else f[s]
            depth = tape.first.get(s if rev else t, tape.end)
            paid[key] = max(paid[key], depth)
        return sum(paid.values())

    independent = sum(2 * min(max(a, b) for a, b in enumerate(needs[p])) for p in pairs)
    work = [one_way(m) for m in range(3)]
    work.append(independent)
    work.extend(shared_work(pairs, f, r, needs, d) for d in (False, True))
    return work, optimum(f, r, needs)


def costs(edges, pairs, bridges):
    full, original = references(edges, pairs)
    left = {s for s, _ in pairs} | bridges
    right = {t for _, t in pairs} | bridges
    reduced = [(s, t) for s, t in edges if s in left and t in right]
    projected, restricted = references(reduced, pairs)
    work = full + [projected[4], projected[4], projected[0]]
    work.extend([projected[4] if bridges else 0] * 3)
    return work, [0] * 4 + [original] * 2 + [restricted] * 2 + [0] * 4
