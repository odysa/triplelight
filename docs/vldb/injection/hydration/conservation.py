"""Infer additional bounds from the shape of a successful seed and the invocation counters."""
from dataclasses import dataclass
from itertools import product
from math import prod

from . import refine
from ..factor_span import require


@dataclass(frozen=True)
class Band:
    searches: tuple
    visits: tuple
    traversals: tuple
    discoveries: tuple

    def get(self, name):
        return getattr(self, name)


ZERO = Band(*[(0, 0)]*4)
FIELDS = ("searches", "visits", "traversals", "discoveries")


def anchored(path, low, high, remaining, metrics, *, nested):
    """The queue holds only endpoint states. Paired bodies are excluded at syntax matching."""
    k = len(path.links)
    require(k and path.kind in {"star", "maybe", "plus"}, "invalid multi-hop root")
    extra = int(path.kind == "plus")
    if nested:
        # Every contributing endpoint of the outer search induces a child lookup, hits included.
        top = remaining + extra
        least = 1
    else:
        top = high + extra
        least = low
    reach = min(top, metrics["peak_live"], metrics["discoveries"])
    probes = 1 if path.kind == "maybe" else reach
    lower = max(0, least - 1 + extra)
    return Band((int(lower > 0), k * probes + (remaining if nested else 0)),
                (lower, k * probes * reach + (high if nested else 0)), (1, 1), (least, reach))


def bounds(seed, head, low, high, remaining, metrics):
    """Intervals for a noncached or missed positive seed, possibly intentionally loose."""
    atoms = seed.pattern.required
    if head.kind == "DIRECT" and len(atoms) == 1:
        visits = metrics["visits"] if seed.mode == "DIAGONAL" else high
        return Band((1, 1), (low, visits), (0, 0), (0, 0))
    if seed.mode == "ANCHORED" and head.kind != "DIRECT":
        if len(atoms) == 1:
            return anchored(atoms[0], low, high, remaining, metrics, nested=False)
        paths = [a for a in atoms if a.kind != "edge"]
        if not seed.flat and len(atoms) == 2 and len(paths) == 1:
            # Two variable vertices, one anchored path, one direct leaf edge.
            return anchored(paths[0], low, high, remaining, metrics, nested=True)
    positive_edge = int(head.kind in {"DIRECT", "PLUS"})
    return Band((positive_edge, metrics["searches"]), (positive_edge, metrics["visits"]),
                (0, metrics["traversals"]), (0, metrics["discoveries"]))


def conserve(metrics, terms, key):
    """Split an observed total into contributions from substituted and retained seeds."""
    paid, left = [0, 0], [0, 0]
    for replace, band in terms:
        lo, hi = band.get(key)
        if lo > hi:
            return None
        group = paid if replace else left
        group[0] += lo
        group[1] += hi
    minimum = max(paid[0], metrics[key] - left[1])
    maximum = min(paid[1], metrics[key] - left[0])
    return (minimum, maximum) if minimum <= maximum else None


def one_mask(seeds, heads, hints, bands, hits, metrics):
    charged = sum(int(h.key > 0) for h in heads)
    if sum(hits) > metrics["hits"] or charged - sum(hits) > metrics["writes"]:
        return None
    inner = metrics["lookups"] - charged
    # Nonempty successful components must extend every child at least once, unless cached whole.
    needed = any(not s.flat and not hit for s, hit in zip(seeds, hits, strict=True))
    if (inner > 0) != needed:
        return None
    terms = [(n is not None, ZERO if hit else band)
             for hit, n, band in zip(hits, hints, bands, strict=True)]
    split = {key: conserve(metrics, terms, key) for key in FIELDS}
    if not all(split.values()):
        return None
    return tuple(visit + seek for visit, seek in zip(split["visits"], split["searches"], strict=True))


def invert(row, seeds, hints, heads, first):
    require(row["status"] == "count" and row["rows"] and any(hints), "nonpositive or no substitution")
    old = refine.refine(row, seeds, hints, heads, first)
    metrics = row["metrics"]
    remaining = metrics["lookups"] - sum(int(h.key > 0) for h in heads)
    possible = [(False, True) if h.key > 0 and not f else (False,)
                for h, f in zip(heads, first, strict=True)]
    if prod(map(len, possible)) > 4096:
        return old | dict(skipped=1)
    residual, remainder = divmod(row["rows"], prod(n for n in hints if n))
    require(remainder == 0 and residual > 0 and (not all(hints) or residual == 1), "wrong residual")
    floor = residual if hints.count(None) == 1 else 1
    bands = [bounds(seed, head, size or floor, size or residual, remaining, metrics)
             for seed, head, size in zip(seeds, heads, hints, strict=True)]
    lo, hi, rejected, accepted = None, None, 0, 0
    for hits in product(*possible):
        pair = one_mask(seeds, heads, hints, bands, hits, metrics)
        if pair is None or pair[0] > old["upper"] or pair[1] < old["lower"]:
            rejected += 1
            continue
        accepted += 1
        lo = pair[0] if lo is None else min(lo, pair[0])
        hi = pair[1] if hi is None else max(hi, pair[1])
    require(accepted, "no feasible cache mask")
    lo, hi = max(lo, old["lower"]), min(hi, old["upper"])
    require(lo <= hi, "impossible contribution interval")
    return dict(lower=lo, upper=hi, masks=accepted, rejected=rejected, exact=int(lo == hi),
                raised=lo-old["lower"], reduced=old["upper"]-hi)
