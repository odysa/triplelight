"""Pin measured V6 frame widths and attach compressed, anonymous request intervals."""

from collections import Counter
from dataclasses import dataclass

from demand_model import Limits, Problem, natural, require
from demand_profile import BLOCK, FROZEN, V6, audit, digest, unpack
from sp2_profile import PIN, reference


@dataclass(frozen=True)
class Scene:
    primary: tuple
    donors: tuple
    offers: dict
    observed: frozenset


def scene(intervals, primary, donors, observed):
    observed = frozenset(observed)
    offers = {}
    for rank, start, n, _ in intervals:
        offers[rank] = tuple(range(start // BLOCK, (start + n - 1) // BLOCK + 1))
    require(set(observed) <= offers.keys() and len(primary) == len(donors), "unaligned source")
    return Scene(tuple(primary), tuple(donors), offers, observed)


def layouts():
    data = unpack(V6)
    checked = audit(data)
    result = {}
    for scale in FROZEN:
        primary = checked[scale]["ATR"][0]
        chosen = checked[scale]["ASTR"][0]["pos"]["references"]
        target = data["panels"][scale]["target"]
        result[scale] = scene(target["intervals"], primary["pos"]["lengths"], primary["osp"]["lengths"],
                              map(int, chosen))
    _, old, intervals = reference()
    result["sp2"] = scene(intervals, [v[0] for v in old["pos"]], old["osp"],
                          [i for i, row in enumerate(old["pos"]) if row[2]])
    return result


def workload(profile, demand, n):
    if demand == "scan":
        return [(tuple(range(n)), 1)]
    rows = profile["requests"][demand]
    if demand == "packet":
        require([i for i, _ in rows] == list(range(24, 48)), "unexpected OPS requests")
        cases = []
        for _, pair in rows:
            require(len(pair) == 2 and all(natural(a) and natural(b) and a < b <= n for a, b in pair), "invalid OPS intervals")
            cases.append((tuple(sorted({i for a, b in pair for i in range(a, b)})), 1))
        return cases
    require(all(natural(a) and natural(b) and natural(w) and w and a < b <= n for a, b, w in rows)
            and rows == sorted(rows) and len({(a, b) for a, b, _ in rows}) == len(rows), "invalid interval counts")
    return [(tuple(range(a, b)), w) for a, b, w in rows]


def validate(scene, profile):
    n = len(scene.primary)
    physical, direct, links = (profile[k] for k in ("scatter", "direct", "links"))
    require(all(natural(v) for items in (physical, direct, links) for v in items), "non-integer rank")
    require(sorted(physical) == list(range(n)) and sorted(set(direct)) == direct and
            set(direct) <= scene.offers.keys() and sorted(set(links)) == links, "invalid geometry")
    available = set(direct)
    require(all(i in available and i - 1 in available and physical[i - 1] + 1 == physical[i] for i in links),
            "invalid physical link")
    for kind in ("prefix", "predicate"):
        # Every consecutive edge of the frame sequence is crossed by at most one key.
        boundaries = Counter()
        covered = set()
        for ranks, weight in workload(profile, kind, n):
            covered.update(ranks)
            for i in ranks[:-1]:
                boundaries[i] += weight
        require(len(covered) == n and max(boundaries.values(), default=0) <= 1, "invalid key boundaries")


def inputs(records):
    require(records["sources"] == {"yago": digest(V6), "sp2": PIN}, "unexpected geometry inputs")
    sources = layouts()
    require(records["profiles"].keys() == sources.keys(), "missing graph")
    for scale, source in sources.items():
        profile = records["profiles"][scale]
        validate(source, profile)
        require(bool(profile["requests"]["packet"]) == (scale != "sp2"), "wrong packet")
        yield scale, source, profile


def problem(scene, profile, demand, q, call):
    requests = workload(profile, demand, len(scene.primary))
    return Problem(scene.primary, scene.donors, scene.offers, profile["links"],
                   ((ranks, q * count) for ranks, count in requests), Limits(call))


def extents(requests, physical):
    """Primary reads must follow both physical and logical order with no skipped POS frame."""
    for ranks, weight in requests:
        start = previous = ranks[0]
        for rank in ranks[1:]:
            if rank != previous + 1 or physical[rank] != physical[previous] + 1:
                yield start, previous + 1, weight
                start = rank
            previous = rank
        yield start, previous + 1, weight
