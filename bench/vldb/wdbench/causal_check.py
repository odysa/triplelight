"""Audit options against immutable directory geometry, independently of the policy implementation."""
import argparse
from bisect import bisect_left
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from audit_pack import require
from causal import Step
from causal_replay import FILE, SHA256, read, replay
from causal_study import POLICIES
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement_study import instances
from prepare import digest
from source_fences import MASK_HEADER, NET_POOL


class Prices:
    """Reverse grouping, charging fixed buffers before each request's adjustable grant."""

    def __init__(self, axis, req):
        self.axis = axis
        self.req = req

    def width(self, first, last):
        return self.axis[last]-self.axis[first] if first < last else 0

    def price(self, held, clip=None, low=False):
        cost = self.req.plan.low if low else self.req.plan.high
        spare = NET_POOL-held-cost.fixed
        require(spare >= min(6171,cost.adjustable), "not enough for a single frame")
        cap = min(262144,spare) if cost.adjustable else 262144
        spans = [self.req.core if low else self.req.plan.outer]
        if clip:
            i,j = spans[0]
            spans = [(i, min(j,clip[0])), (max(clip[1],i), j)]
        count = 0
        for a,b in spans:
            while a < b:
                previous = bisect_left(self.axis, self.axis[b]-cap, a, b)
                require(previous < b, "unreadable frame")
                b = previous
                count += 1
        return count

    def menu(self, max_payload):
        """Enumerate all widths without relying on the monotone merge or early termination."""
        a,b = self.req.core
        pairs = [(a,t) for t in range(a+1,b+1)] + [(t,b) for t in range(a+1,b)]
        result = []
        for i,j in pairs:
            w = self.width(i,j)
            if w > max_payload:
                continue
            held = MASK_HEADER+w
            result.append(((i,j), w, self.price(held), self.price(held,(i,j))))
        return result

    def prior(self, resident):
        if resident is None:
            return (0,0,0,0), False
        owner, span = resident
        same = owner == self.req.plan.origin
        held = MASK_HEADER+self.width(*span)
        a,b = self.req.core
        visible = self.width(max(a,span[0]),min(b,span[1])) if same else 0
        return (held-MASK_HEADER, visible, self.price(held), self.price(held,span) if visible else 0), same


def audit(axis, requests, data, name):
    """Call after replay(). Resolve actual resident spans and prove every selected offer."""
    info = data["results"][name]
    histories = [data["catalogue"][t] for t in info["traces"]]
    states = [None]*len(histories)
    maximum = max(p.ceiling for p in POLICIES)-MASK_HEADER
    counters = Counter(dict(overlapping_holds=0, same_owner_holds=0))
    for t, req in enumerate(requests):
        window = Prices(axis, req)
        for charge, key in ((0, "no_slot"), (16, "empty")):
            limits = [window.price(charge, low=True), window.price(charge)]
            require(limits == info[key][t], "wrong call interval")
        lower = limits[0]
        opportunities = window.menu(maximum)
        counters["edge_extents"] += len(opportunities)

        @lru_cache(maxsize=512)
        def choose(stock, budget, spend, whole):
            winner = None
            tested = []
            for span, width, cold, next_price in opportunities:
                if width > stock or whole and span != req.core:
                    continue
                tested.append(width)
                next_budget = min(2**64-1,budget+lower-cold) if spend else 0
                if cold > budget+lower or next_price > next_budget+lower:
                    continue
                rank = (width, -cold-next_price, -span[0])
                if winner is None or rank > winner[0]:
                    winner = rank, span, width, cold, next_price
            if winner is None:
                return (len(tested),0,0,0), None
            _, span, width, cold, next_price = winner
            return (sum(w >= width for w in tested), width, cold, next_price), span

        for i, (policy, history) in enumerate(zip(POLICIES, histories, strict=True)):
            x = Step(*history[t])
            prior, same = window.prior(states[i])
            require(tuple(x[1:5]) == prior, "incorrect carried prices")
            previous = Step(*history[t-1]) if t else None
            spend = policy.calls == "bank"
            budget = previous.bank if spend and previous else 0
            stock = previous.stock if previous else policy.ceiling-MASK_HEADER
            if x.action == "hit":
                require(x.tested == x.offer == x.fill == x.reuse == 0, "gratuitous offer")
            else:
                quoted, span = choose(stock, budget, spend, policy.width == "whole")
                require(tuple(x[5:9]) == quoted, "offer ranking or search effort changed")
                if x.action == "fill":
                    require(span is not None, "missing acquisition")
                    states[i] = req.plan.origin, span
                elif x.action == "idle":
                    states[i] = None
                elif same:
                    counters["same_owner_holds"] += 1
                    counters["overlapping_holds"] += bool(x.overlap)
            counters["events"] += 1
        choose.cache_clear()
    return dict(counters)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    require(digest(FILE.read_bytes()) == SHA256, "changed input archive")
    data = read(FILE)
    replay(data)
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    dictionary, traces = sparse(args.store, tables, proof, 0)
    schedules = instances(corpus, axes[0], tables[0], proof, dictionary, traces[0][0])
    result = {k: audit(axes[0], requests, data, k) for k, requests in schedules.items()}
    print(json.dumps(result, sort_keys=True, indent=2))
