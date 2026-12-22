"""Charge vector views against the portion of a positional read sent directly to the lease."""
from typing import NamedTuple

from aligned_groups import counts, organize, select
from audit_pack import require


# A complete V5 triple frame has three 9-byte lane headers and at
# least one nonconstant lane with 256 one-bit (or wider) codes.
FULL = 27 + 256 // 8


def guaranteed_bypass(retained):
    # A mixed group hitting only a final partial frame from K must
    # include K's left boundary, making that partial frame the whole K.
    return min(retained, FULL)


class Need(NamedTuple):
    temporary: int
    descriptors: int
    bypass: int

    @property
    def table(self):
        return self.descriptors * 16


def requests(axis, window, cap, mode):
    """Order- and partition-preserving temporary storage for complete V5 frame reads."""
    _, a, b, _ = window
    q = counts(axis, window, cap)
    require(mode in ("forward", "aligned"), "unrecognized partition")
    choice = select(q, q.total).align if mode == "aligned" else "none"
    for l, r in organize(axis, window, cap, choice):
        n = axis[r] - axis[l]
        direct = max(0, axis[min(b, r)] - axis[max(a, l)])
        boundaries = int(l < a < r) + int(l < b < r)
        yield Need(n - direct, boundaries + int(bool(boundaries)), direct)


class Plan(NamedTuple):
    allocations: int
    volume: int
    peak: int
    phases: tuple


def longest(items, scratch):
    """Fewest contiguous allocation phases. Zero temporary bytes require no allocation."""
    phases = []
    lo = work = 0
    start = 0
    for i, item in enumerate(items):
        if item.temporary + item.table > scratch:
            return None
        if max(lo, item.temporary) + max(work, item.table) > scratch:
            phases.append((start, i, lo, work))
            lo = work = 0
            start = i
        lo = max(lo, item.temporary)
        work = max(work, item.table)
    if lo:
        phases.append((start, len(items), lo, work))
    return Plan(len(phases), sum(x[2] for x in phases),
                max((x[2] + x[3] for x in phases), default=0), tuple(phases))


def optimize(items, scratch):
    """Fewest allocations, then total requested capacity, then simultaneous logical peak."""
    scores = [Plan(0, 0, 0, ())]
    for end in range(1, len(items) + 1):
        sizes = table = 0
        best = None
        for start in range(end - 1, -1, -1):
            item = items[start]
            sizes = max(sizes, item.temporary)
            table = max(table, item.table)
            if sizes + table > scratch:
                break
            p = scores[start]
            if not sizes:
                # Such groups can share the allocation on either side.
                candidate = p
            else:
                step = (start, end, sizes, table)
                candidate = Plan(p.allocations + 1, p.volume + sizes, max(p.peak, sizes + table),
                                 p.phases + (step,))
            best = candidate if best is None else min(best, candidate)
        if best is None:
            return None
        scores.append(best)
    return scores[-1]


def explain(axis, window, cap, mode):
    i, a, b, j = window
    scratch = min(cap, axis[j] - axis[i])
    items = tuple(requests(axis, window, cap, mode))
    bypass = guaranteed_bypass(axis[b] - axis[a])
    require(all(x.bypass >= bypass for x in items if x.descriptors), "short V5 group")
    greedy = longest(items, scratch)
    best = optimize(items, scratch)
    require(greedy is not None and greedy.allocations == best.allocations <= 3,
            "phase count disagreement")
    for plan in (greedy, best):
        previous = 0
        for begin, end, temporary, table in plan.phases:
            require(previous <= begin < end <= len(items)
                    and all(x.temporary == 0 for x in items[previous:begin]), "missed group")
            require(max(x.temporary for x in items[begin:end]) == temporary
                    and max(x.table for x in items[begin:end]) == table
                    and temporary + table <= scratch, "invalid phase")
            previous = end
        require(all(x.temporary == 0 for x in items[previous:]), "unfunded suffix")
    return dict(groups=len(items), scratch=scratch, descriptors=sum(x.descriptors for x in items),
                vectors=sum(x.descriptors > 0 for x in items),
                separate=scratch+max(x.table for x in items), greedy=greedy, best=best)
