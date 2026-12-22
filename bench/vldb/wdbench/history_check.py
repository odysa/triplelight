"""Reconstruct paid history decisions using the independent backwards directory reader."""
import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from audit_pack import require
from causal import Step
from causal_check import Prices
from causal_study import POLICIES
from history_replay import FILE, SHA256, read, replay
from history_study import GATES, WINDOWS
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement_study import instances
from prepare import digest
from source_fences import MASK_HEADER
from source_screen import groups, verify


class Active(Prices):
    def __init__(self, axis, req, debit):
        super().__init__(axis, req)
        self.debit = debit

    def price(self, held, clip=None, low=False):
        return super().price(held+self.debit,clip,low)


def openings(menu, core, lower):
    @lru_cache(maxsize=1024)
    def winner(stock, credit, spend, whole):
        feasible = []
        for span, width, fill, repeat in menu:
            if width <= stock and (not whole or span == core):
                feasible.append((width,span,fill,repeat))
        # Order all legal plans first. Check both independent price
        # constraints before comparing the primary payload.
        best = []
        for width, span, fill, repeat in feasible:
            if fill <= lower+credit and repeat <= lower+(min(2**64-1,credit+lower-fill) if spend else 0):
                best.append((-width,fill+repeat,span,fill,repeat))
        if not best:
            return (len(feasible),0,0,0),None
        negative, _, span, fill, repeat = min(best)
        count = sum(v >= -negative for v,*_ in feasible)
        return (count,-negative,fill,repeat),span
    return winner


def audit(axis, requests, data, name):
    counters = Counter()
    info = data["results"][name]
    ids = [r.plan.origin for r in requests]
    for h, layer in zip(WINDOWS,info["panels"],strict=True):
        debit = 8*(h+1)
        options = [(g,p,data["catalogue"][k]) for g,tags in zip(GATES,layer["traces"],strict=True)
                   for p,k in zip(POLICIES,tags,strict=True)]
        states = [None]*len(options)
        for t,req in enumerate(requests):
            previous = ids[:t][::-1]
            distance = 1+previous.index(ids[t]) if ids[t] in previous else 0
            seen = previous[:h].count(ids[t])
            window = Active(axis, req, debit)
            require(layer["seen"][t] == seen and info["events"][t] == [distance,window.width(*req.core)],
                    "wrong anonymous history")
            lower,upper = window.price(16,low=True),window.price(16)
            require(layer["empty"][t] == [lower,upper], "wrong charged control")
            menu = window.menu(max(p.ceiling for p in POLICIES)-MASK_HEADER-debit)
            choose = openings(menu,req.core,lower)
            counters["edges"] += len(menu)
            for i,(gate,policy,trace) in enumerate(options):
                row = Step(*trace[t])
                earlier = Step(*trace[t-1]) if t else None
                resident,same = window.prior(states[i])
                require(resident == tuple(row[1:5]), "wrong prior slot")
                if row.action == "hit" or seen < gate:
                    quote, span = (0,0,0,0), None
                else:
                    stock = earlier.stock if t else policy.ceiling-MASK_HEADER-debit
                    spend = policy.calls == "bank"
                    credit = earlier.bank if spend and t else 0
                    quote, span = choose(stock, credit, spend, policy.width == "whole")
                require(tuple(row[5:9]) == quote, "wrong gated offer")
                if row.action == "fill":
                    require(span is not None, "unexpected fill")
                    states[i] = ids[t],span
                elif row.action == "idle":
                    states[i] = None
                elif row.action == "hit" and seen < gate:
                    counters["aged_hits"] += 1
                elif row.action == "hold" and same:
                    counters["bypasses"] += 1
                counters["events"] += 1
            choose.cache_clear()
    return dict(counters)


def check(pool, axis, table, proof, terms, traces):
    require(digest(FILE.read_bytes()) == SHA256, "changed evidence")
    data = read(FILE)
    replay(data)
    schedules = instances(pool,axis,table,proof,terms,traces)
    _, sides = verify(pool,axis,table,proof,terms,traces)
    keys = []
    for case in pool:
        physical = []
        for _, grouping in groups([case]):
            requests = [sides.get(k) for k in grouping]
            if all(requests):
                owner = min(requests,key=lambda s:s.rows)
                if any(s.rows > 16*owner.rows for s in requests):
                    physical.append(owner.origin)
        require(len(physical) <= 1, "multiple requests from the same query")
        keys.extend(physical)
    require(keys == [r.plan.origin for r in schedules["corpus"]], "unexpected sources")
    return {k:audit(axis,reqs,data,k) for k,reqs in schedules.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    dictionary, traces = sparse(args.store, tables, proof, 0)
    audit_result = check(corpus,axes[0],tables[0],proof,dictionary,traces[0][0])
    print(json.dumps(audit_result,indent=2,sort_keys=True))
