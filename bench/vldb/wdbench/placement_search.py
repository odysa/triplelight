"""Bound arbitrary one-slot placements by searching rectangles of physical frame endpoints."""
from bisect import bisect_right
from collections import Counter

from audit_pack import require
from frame_cache import Domain, overlap
from lifetime import Reader, curve, edge_choices, interval_pairs
from placement import BASE, CAP, CEILING, Context, Skyline, intersect, optimum
from source_budget import CONTROL
from source_fences import MASK_HEADER
from source_screen import signature


def zero(_):
    return 0


class Exposure:
    def __init__(self, reader, span, times, ceiling, header):
        self.reader = reader
        self.axis = reader.axis
        self.domain = Domain(self.axis, *span)
        self.ceiling, self.header = ceiling, header
        self.stages = []
        begin = times[0]
        for t in times[1:]:
            between = curve(reader.prices[begin:t]) if t > begin else zero
            demand, visible, balance = reader.rows[t]
            initial = reader.prices[t][0][1]
            self.stages.append((between, between(0), demand, visible, balance, initial))
            begin = t+1

    def estimate(self, span, least, most):
        # With a singleton span both endpoints of the debit agree, and
        # the two uncovered counts already imply the volume lower bound.
        change = high = value = 0
        for gap, prior, demand, visible, balance, initial in self.stages:
            change += gap(least)-prior
            high = max(high, change)
            remaining = self.reader.residual(demand, balance, span, least)
            if most > least:
                cap = min(CONTROL, balance-least)
                bytes_left = self.axis[demand[1]]-self.axis[demand[0]]-min(
                    most-self.header, overlap(self.axis, demand, span))
                remaining = max(remaining, (bytes_left+cap-1)//cap)
            change += remaining-initial
            high = max(high, change)
            value += min(most-self.header, overlap(self.axis, visible, span))
        return change, high, value, least

    def precise(self, span):
        charge = self.axis[span[1]]-self.axis[span[0]]+self.header
        require(self.header < charge <= self.ceiling, "illegal witness")
        return self.estimate(span, charge, charge)

    def bound(self, box):
        a, b, c, d = box
        smallest = self.domain.narrowest((a, b), (c, d), self.domain.span)
        if not smallest:
            return None
        least = self.header+self.axis[smallest[1]]-self.axis[smallest[0]]
        if least > self.ceiling:
            return None
        most = min(self.ceiling, self.header+self.axis[d]-self.axis[a])
        return self.estimate((a, d), least, most)

    def candidates(self):
        first, stop = self.domain.span
        room = self.ceiling-self.header
        return sum(bisect_right(self.axis, self.axis[a]+room, a+1, stop+1)-1-a
                   for a in range(first, stop))

    def edges(self):
        out = Skyline()
        for span in edge_choices(self.axis, self.domain.span, self.ceiling, self.header):
            out.add(self.precise(span))
        return out.rows()


def children(rect):
    a, b, c, d = rect
    if b-a > d-c:
        mid = (a+b)//2
        return [(a, mid, c, d), (mid+1, b, c, d)]
    mid = (c+d)//2
    return [(a, b, c, mid), (a, b, mid+1, d)]


def search(job, seeds, useful, cap):
    """Intervals form a triangle in the root rectangle. Never discard a censored region."""
    lower, uncertain = Skyline(), Skyline()
    for item in seeds:
        lower.add(item)
    start, end = job.domain.span
    stack = [(start, end-1, start+1, end)]
    counts = Counter()
    visited = 0
    while stack and visited < cap:
        box = stack.pop()
        visited += 1
        bound = job.bound(box)
        if not bound:
            counts["empty"] += 1
        elif lower.includes(bound) or (bound[0] >= 0 and not bound[2]):
            counts["dominated"] += 1
        elif not useful(bound):
            counts["global"] += 1
            uncertain.add(bound)
        else:
            a, b, c, d = box
            if a == b and c == d:
                lower.add(job.precise((a, c)))
                counts["leaf"] += 1
            else:
                counts["split"] += 1
                stack.extend(children(box))
    if stack:
        counts["pending"] = len(stack)
    require(counts["split"]*2+1 == visited+len(stack), "unrecorded branch")
    return lower.rows(), uncertain.rows(), dict(counts), signature(stack), visited


def panel(axis, requests, prior, *, cap=CAP, ceiling=CEILING, header=MASK_HEADER, base=BASE):
    reader = Reader(axis, requests, ceiling, True)
    require(reader.total(0) == base, "reference changed")
    jobs, seeded = {}, {}
    for a, b, chain in interval_pairs(requests):
        job = Exposure(reader, requests[chain[0]].core, chain, ceiling, header)
        jobs[a,b] = job
        seeded[a,b] = job.edges()
    require(set(prior) == set(jobs), "missing optimistic context")
    size = max(j for _,j in jobs)+1
    incumbent = optimum(seeded, size, base)
    context = Context(prior, size, base)
    accepted, relaxed, report = {}, {}, []
    remaining = cap
    for pair, job in sorted(jobs.items()):
        useful = context.worth(pair, incumbent)
        legal, opening, nodes, seal, tested = search(job, seeded[pair], useful, remaining)
        remaining -= tested
        accepted[pair] = legal
        if nodes.get("pending"):
            extra = [(d, max(0, d), v, 0) for d,v,_ in prior[pair]]
        else:
            extra = intersect(opening, prior[pair])
        relaxed[pair] = legal+extra
        report.append(dict(pair=pair, edges=seeded[pair], accepted=legal, open=opening,
                           nodes=nodes, unresolved=seal, tested=tested, candidates=job.candidates()))
    return dict(incumbent=incumbent, lower=optimum(accepted, size, base),
                upper=optimum(relaxed, size, base), evaluated=cap-remaining, tree=report)
