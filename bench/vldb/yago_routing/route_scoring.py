"""Streaming local route projection with a second physical reconstruction on the selected layout."""

from collections import Counter
from dataclasses import dataclass, field
from hashlib import sha256
import json

from route_cut import solve
from route_layout import require
from route_verify import Journal


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class Constraints:
    hard: set = field(default_factory=set)
    clauses: set = field(default_factory=set)
    touched: set = field(default_factory=set)

    def include(self, other):
        self.hard.update(other.hard)
        self.clauses.update(other.clauses)
        self.touched.update(other.touched)

    def record(self):
        return dict(arcs=len(self.hard), conditional=len(self.clauses), touched=len(self.touched),
                    digest=fingerprint([sorted(self.hard), sorted(self.clauses)]))


def summarize(design, constraints, catalog):
    result = dict(projected=constraints.record(), global_nodes=design.nodes)
    best = None
    for label, options in (("selected", {}), ("inline", {"keep_all": True}), ("full_table", {"fixed_table": True}),
                           ("indexed", {"indexed": True}), ("indexed_inline", {"indexed": True, "keep_all": True})):
        placement, cuts = design.place(constraints.hard, constraints.clauses, **options)
        packed = dict(omitted=sorted(placement.omitted), mappings=sorted(placement.mappings))
        key = fingerprint(packed)
        require(catalog.setdefault(key, packed) == packed, "placement fingerprint collision")
        result[label] = dict(savings=placement.savings, mappings=len(placement.mappings),
                             omitted=len(placement.omitted), active=len(constraints.touched & placement.omitted),
                             placement=key, cuts=cuts)
        if options.get("indexed"):
            result[label]["directory"] = design.directory(placement.mappings)
            if label == "indexed":
                indexed = placement
        if best is None:
            best = placement
        require(best.savings >= placement.savings, "missed a restricted alternative")
    require(indexed.savings >= result["indexed_inline"]["savings"], "missed indexed baseline")
    return result, best, indexed


def score(design, prices, jobs, catalog):
    constraints = Constraints()
    stats = Counter()
    layout = design.layout
    for probe, weight in jobs():
        local = solve(design, probe, prices)
        constraints.hard.update(local.implications)
        constraints.clauses.update(local.conditional)
        constraints.touched.update((r, i) for r, ranks in enumerate(probe.requested) for i in ranks)
        direct, alternative = layout.controls(probe, prices.call)
        stats["direct"] += direct * weight
        stats["alternative"] += alternative * weight
        stats["floor"] += local.price * weight
        stats["factors"] += 1
        stats["weighted_factors"] += weight
        stats["vertices"] += local.vertices
        stats["arcs"] += local.arcs
        stats["peak_vertices"] = max(stats["peak_vertices"], local.vertices)
        stats["peak_arcs"] = max(stats["peak_arcs"], local.arcs)
    result, bare, indexed = summarize(design, constraints, catalog)

    def witness(winner):
        journal = Journal()
        for probe, weight in jobs():
            plan = solve(design, probe, prices, winner)
            journal.add(design, probe, plan, prices, winner, weight)
        return journal.receipt(stats["floor"], prices)

    original = witness(bare)
    changed = result["selected"]["placement"] != result["indexed"]["placement"]
    return dict(result, local=dict(stats), witness=original,
                indexed_witness=witness(indexed) if changed else original), constraints
