"""Bind both rank projections to the checked V8 geometry and assign independent directional demand."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_demand"))
from demand_inputs import inputs, workload
from demand_model import Limits, Problem, natural, require
from duplex_profiles import BLOCK, SOURCE, digest, intervals, links, unpack


def check_pair(starts, rows, block=BLOCK):
    """In each direction verify disjoint source slices and exact reciprocal offsets on all overlaps."""
    offers = tuple(dict(intervals(mapping, rows, block)) for mapping in starts)
    for side, mapping in enumerate(starts):
        previous = 0
        for i in sorted(mapping, key=mapping.__getitem__):
            start = mapping[i]
            require(start >= previous, "intersecting donor slices")
            previous = start + min(block, rows - block * i)
            for j in offers[side][i]:
                if j in starts[1 - side]:
                    other = starts[1 - side][j]
                    require(start + other == (i + j) * block and i in offers[1 - side][j],
                            "nonreciprocal overlap")
    return offers


def validate_questions(reverse, n, packet):
    rows = reverse["requests"]["packet"]
    require([i for i, _ in rows] == (list(range(48, 72)) if packet else []), "missing reverse slots")
    for _, pair in rows:
        require(len(pair) == 2 and all(natural(a) and natural(b) and a < b <= n for a, b in pair),
                "invalid reverse probes")
    for name in ("object", "prefix"):
        covered = set()
        boundaries = Counter()
        for ranks, count in workload(reverse, name, n):
            covered.update(ranks)
            for i in ranks[:-1]:
                boundaries[i] += count
        require(len(covered) == n and max(boundaries.values(), default=0) <= 1, "invalid reverse boundaries")


def records(data):
    require(data["source"] == digest(SOURCE) and set(data["cases"]) == {"compact", "expanded", "sp2"},
            "different V8 inputs")
    for label, scene, profile in inputs(unpack(SOURCE)):
        reverse = data["cases"][label]
        starts = tuple(dict(reverse[k]) for k in ("pos", "osp"))
        for mapping, role in zip(starts, ("pos", "osp"), strict=True):
            require([list(pair) for pair in sorted(mapping.items())] == reverse[role], "duplicate frame")
        rows = reverse["rows"]
        n = len(scene.primary)
        require(natural(rows) and (rows + BLOCK - 1) // BLOCK == n, "wrong frame count")
        require(0 < reverse["predicates"] < BLOCK, "recheck OSP uniform-pair eligibility")
        offers = check_pair(starts, rows)
        require(offers[0] == scene.offers, "different V8 borrowers")
        seams = tuple(tuple(links(mapping, rows)) for mapping in starts)
        require(set(profile["links"]) <= set(seams[0]), "changed forward permission")
        validate_questions(reverse, n, label != "sp2")
        yield label, RolePair(scene, offers, seams, profile, reverse)


class RolePair:
    def __init__(self, scene, offers, seams, profile, reverse):
        self.lengths = scene.primary, scene.donors
        self.offers = offers
        self.seams = seams
        self.profiles = profile, reverse

    def requests(self, role, shape):
        n = len(self.lengths[role])
        data = self.profiles[role]
        if shape == "family":
            return workload(data, ("predicate", "object")[role], n)
        if role == 1 and shape == "packet":
            return [(tuple(sorted({i for a, b in pair for i in range(a, b)})), 1)
                    for _, pair in data["requests"]["packet"]]
        return workload(data, shape, n)

    def problem(self, shape, weights, call, raw=False):
        # A complete (o,s) OSP key needs at least BLOCK distinct predicates to qualify.
        edges = self.seams if raw else (self.profiles[0]["links"], ())
        result = []
        for role in (0, 1):
            queries = [(ranks, count * weights[role]) for ranks, count in self.requests(role, shape)]
            result.append(Problem(self.lengths[role], self.lengths[1 - role], self.offers[role],
                                  edges[role], queries, Limits(call)))
        return tuple(result)
