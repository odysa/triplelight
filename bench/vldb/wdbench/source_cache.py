"""Project the frozen whole-group rank evidence onto anonymous compressed interval menus."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import json
from pathlib import Path

from audit_pack import require
from cache_quota import BOUNDS, CAP, RULES, ranges
from frame_cache import Domain, Hit, decision, frontier
from paired_geometry import capture, sparse
from paired_scope import pinned
from prepare import digest
from source_budget import COMPETING, CONTROL, FRAME, Scenario, calls, scenarios, study as budget
from source_fences import MASK_HEADER, NET_POOL
from source_screen import groups, signature, verify


SEAL = "9251cb0f49f695153a41772fd59a892ca5f37a85e26f4bc1fc14fc4da6912d29"
PROTOCOL = "1bb869a0b686e758dd67d1fafa401d2b680b12c0"
MODELS = ("interior", "enclosing", "first", "edges")


@dataclass(frozen=True)
class Request:
    plan: Scenario
    core: tuple

    def demand(self, edges):
        return self.plan.interior if edges else self.core

    def hit(self, debit, edges, guaranteed):
        small, large = self.demand(edges), self.plan.outer
        demand, visible = (large, small) if guaranteed else (small, large)
        cost = self.plan.high if guaranteed else self.plan.low
        free = NET_POOL - debit
        require(cost.ask(FRAME) <= free, "unfunded workload")
        # Where the source ceiling is the total span, any larger cap
        # gives identical grouping. Single-batch controls already fit.
        cap = min(CONTROL, free-cost.fixed) if cost.adjustable else CONTROL
        return Hit(demand, visible, cap)


def complete(pool, axis, operands):
    reference = [p for p in scenarios(pool, axis, operands) if p.whole]
    requests = []
    for _, keys in groups(pool):
        sides = [operands[k] for k in keys]
        if not all(sides):
            continue
        sides.sort(key=lambda p: p.rows)
        first = sides[0]
        if sides[-1].rows <= 16 * first.rows:
            continue
        enclosed = first.enclosed(max(s.low for s in sides), min(s.high for s in sides))
        prior = reference[len(requests)]
        require(prior.origin == first.origin and prior.interior == enclosed.interior
                and prior.outer == (first.first, first.stop), "changed whole group")
        requests.append(Request(prior, (enclosed.first, enclosed.stop)))
    require(len(requests) == len(reference) == 170, "wrong whole-group coverage")
    return requests


def repeated(requests):
    by_source = defaultdict(list)
    for i, item in enumerate(requests):
        by_source[item.plan.origin].append(i)
    groups = [indices for indices in by_source.values() if len(indices) >= 2]
    require(len(groups) <= 32, "resident slot demand exceeds model")
    return groups


def legal(group, requests, model):
    if model == "first":
        return requests[group[0]].core
    intervals = [requests[i].demand(model != "enclosing") for i in group]
    left, right = max(x for x, _ in intervals), min(y for _, y in intervals)
    return left, max(left, right)


def cost(axis, hit):
    return calls(axis, hit.demand, hit.cap)


def population(axis, requests, repeat):
    def total(interior):
        return sum(axis[stop]-axis[first] for r in requests
                   for first, stop in [r.plan.interior if interior else r.plan.outer])
    return dict(requests=len(requests), repeated=len(repeat),
                repeats=Counter(str(len(group)) for group in repeat),
                different_interiors=sum(len({requests[i].plan.interior for i in g}) > 1 for g in repeat),
                different_enclosed=sum(len({requests[i].core for i in g}) > 1 for g in repeat),
                nonuniform=sum(len({axis[j+1]-axis[j] for j in range(*r.core)}) > 1 for r in requests),
                interior_bytes=total(True), outer_bytes=total(False),
                commitment=signature([[r.plan.origin, *r.core, *r.plan.interior, *r.plan.outer,
                                       r.plan.low.fixed, r.plan.high.fixed] for r in requests]))


class Menus:
    """Share only anonymous charge and saving triples. No endpoints or source order."""

    def __init__(self, max_debit):
        self.menu = {}
        self.solved = {}
        self.limit = max_debit

    def pack(self, options):
        sorted_options = sorted(options)
        stamp = signature(sorted_options)
        if stamp not in self.solved:
            self.menu[stamp] = sorted_options
            self.solved[stamp] = frontier(sorted_options, self.limit)
        return stamp, self.solved[stamp]


def run(axis, requests, repeat, model, grid, baseline, menus):
    domains = [Domain(axis, *legal(indices, requests, model)) for indices in repeat]
    trace = {}

    def evaluate(debit):
        result = {}
        encoded = {}
        for bound in BOUNDS:
            hits = [r.hit(debit, model == "edges", bound == "guaranteed") for r in requests]
            count = sum(cost(axis, h) for h in hits)
            require(debit or count == baseline, "unresolved initial read count")
            result[bound] = {}
            encoded[bound] = dict(uncached=count)
            for rule in RULES:
                choices = [domain.options([hits[i] for i in g[1:]], MASK_HEADER, whole=rule == "whole")
                           for domain, g in zip(domains, repeat, strict=True)]
                tag, options = menus.pack(choices)
                result[bound][rule] = decision(options, debit, count, baseline)
                encoded[bound][rule] = tag
        trace[str(debit)] = encoded
        return result

    report, keys = ranges(menus.limit, grid, evaluate)
    require(len(trace) == len(keys), "unregistered cap probe")
    return dict(intervals=report, trace=trace)


def study(pool, axis, table, proof, terms, traces):
    prior = budget(pool, axis, table, proof, terms, traces)
    require(digest((json.dumps(prior, indent=2, sort_keys=True)+"\n").encode()) == SEAL,
            "unregistered credit basis")
    _, postings = verify(pool, axis, table, proof, terms, traces)
    requests = complete(pool, axis, postings)
    repeated_keys = repeated(requests)
    threshold = NET_POOL-max(r.plan.high.ask(FRAME) for r in requests)
    require(0 <= threshold <= NET_POOL//2, "invalid grant ceiling")
    cold = prior["whole"]["cells"]
    initial, = [x for x in cold if x["floor"] == FRAME and x["competing"] == 0]
    baseline = [a+b for a, b in zip(prior["whole"]["full_grouped_calls"], initial["extra_calls"])]
    require(baseline[0] == baseline[1], "uncertain baseline")
    grid = sorted({x for x in COMPETING if x <= threshold} | {0, threshold})
    excluded = [x for x in cold if x["floor"] == FRAME and x["competing"] > threshold]
    menus = Menus(threshold)
    models = {name: run(axis, requests, repeated_keys, name, grid, baseline[0], menus)
              for name in MODELS}
    return dict(basis=SEAL, protocol=PROTOCOL, population=population(axis, requests, repeated_keys),
                baseline=baseline[0], header=MASK_HEADER, grid=grid, excluded=excluded,
                cap=CAP, menus=menus.menu, models=models)


def emit(data, archive):
    encoded = (json.dumps(data, separators=(",", ":"), sort_keys=True)+"\n").encode()
    require(len(encoded) <= 32 << 20, "oversize result")
    with archive.open("xb") as file, gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as out:
        out.write(encoded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    native, tables, identity = capture(corpus, args.store)
    lookup, data = sparse(args.store, tables, identity, 0)
    emit(study(corpus, native[0], tables[0], identity, lookup, data[0][0]), args.archive)
