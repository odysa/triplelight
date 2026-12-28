"""Reconstruct matched latency and sensitivity on a fixed, ordered manifest.

All clocks are integer nanoseconds. A matched row contains the original one-based
manifest position, A and B durations and the number of validated output rows.
Removing a clock never changes the denominator of a separate experiment.
"""
from collections import Counter
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class Pair:
    ordinal: int
    a: int
    b: int
    size: int

    @property
    def difference(self):
        return self.b - self.a


class Ranks:
    """Order statistics after an optional, identified single deletion."""

    def __init__(self, records):
        ordered = sorted(records)
        self.order = [v for v, _ in ordered]
        self.indices = {pos: i for i, (_, pos) in enumerate(ordered)}
        self.total = sum(self.order)

    def summarize(self, omit=None):
        index = self.indices[omit] if omit is not None else len(self.order)
        n = len(self.order) - int(omit is not None)
        if n == 0:
            return {"n": 0, "sum": 0}

        def at(i):
            return self.order[i + (i >= index)]
        result = {"n": n, "sum": self.total - (0 if omit is None else self.order[index]),
                  "max": at(n - 1), "min": at(0),
                  "twice_median": at((n - 1) // 2) + at(n // 2)}
        for p in (50, 95, 99):
            result["p" + str(p)] = at((p * n - 1) // 100)
        return result


def ranked(values):
    return Ranks((v, i) for i, v in enumerate(values)).summarize()


def fraction(numerator, denominator):
    return [numerator, denominator] if denominator else None


class Paired:
    def __init__(self, pairs):
        self.pairs = {p.ordinal: p for p in pairs}
        if len(self.pairs) != len(pairs):
            raise ValueError("repeated manifest position")
        self.rows = sum(p.size for p in pairs)
        self.ranks = {name: Ranks((getattr(p, name), p.ordinal) for p in pairs)
                      for name in ("a", "b", "difference")}

    def score(self, omit=None):
        stats = {name: r.summarize(omit) for name, r in self.ranks.items()}
        a, b = (stats[key]["sum"] for key in ("a", "b"))
        rows = self.rows - (0 if omit is None else self.pairs[omit].size)
        return dict(stats, output_rows=rows, sum_ratio_a_b=fraction(a, b))

    def interval(self, assigned, width):
        """One nonempty interval on the full roster, including unmatched holes."""
        gains = [0] * assigned
        for p in self.pairs.values():
            if not 1 <= p.ordinal <= assigned:
                raise ValueError("rank outside roster")
            gains[p.ordinal - 1] = -p.difference
        best = None
        for start in range(assigned):
            saved = 0
            for end in range(start, min(assigned, start + width)):
                saved += gains[end]
                if best is None or saved > best[0]:
                    best = saved, start + 1, end + 1
        if best is None:
            raise ValueError("empty roster or deletion width")
        saved, left, right = best
        rest = [p for i, p in self.pairs.items() if not left <= i <= right]
        return dict(first=left, last=right, saved_ns=saved, remaining=Paired(rest).score())

    def detail(self, assigned):
        """Compute only nontrivial leave-one-out changes. Others equal the full score."""
        total = self.score()
        gains = [-p.difference for p in self.pairs.values()]
        return dict(score=total, assigned=assigned,
                    faster=sum(v > 0 for v in gains), slower=sum(v < 0 for v in gains),
                    ties=gains.count(0), positive_savings_ns=sum(v for v in gains if v > 0),
                    negative_savings_ns=sum(v for v in gains if v < 0),
                    drop_best_run=self.interval(assigned, 10),
                    omit={str(k): self.score(k) for k in self.pairs})


def pairs(left, right, mask):
    if len(left) != len(right):
        raise ValueError("unaligned arms")
    result = []
    for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
        if a["case"] != b["case"] or a["mode"] != b["mode"]:
            raise ValueError("arm order")
        if a["case"] not in mask or (a["reference"], b["reference"]) != ("match", "match"):
            continue
        if a["typed"] != b["typed"]:
            raise ValueError("inconsistent matches")
        field = a["mode"] + "_ns"
        result.append(Pair(i, a[field], b[field], a["typed"][0]))
    return result


def transitions(left, right, mask):
    categories = {key: Counter() for key in ("verified", "complete", "statuses", "grades")}
    changed, verified, complete = [], [], []
    for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
        if a["case"] != b["case"]:
            raise ValueError("transition order")
        if a["case"] not in mask:
            continue
        for field, name in (("status", "statuses"), ("reference", "grades")):
            categories[name][a[field] + " -> " + b[field]] += 1
        if a["status"] != b["status"] or a["reference"] != b["reference"]:
            changed.append(i)
        for key, log, field, value in (("verified", verified, "reference", "match"),
                                        ("complete", complete, "status", "ok")):
            side = {(True, True): "both", (False, False): "neither",
                    (True, False): "A", (False, True): "B"}[a[field] == value, b[field] == value]
            categories[key][side] += 1
            if side in ("A", "B"):
                log.append([i, side])
    return dict(categories, changes=changed, verified_one_side=verified, complete_one_side=complete)


def agreements(panel, reference):
    result = {}
    for x, y in combinations(panel, 2):
        stats = {}
        for i, (a, b) in enumerate(zip(panel[x], panel[y], strict=True), 1):
            if a["case"] != b["case"]:
                raise ValueError("cross-arm order")
            category = "referenced" if a["case"] in reference else "unreferenced"
            counts = stats.setdefault(category, Counter())
            counts["assigned"] += 1
            if "typed" in a and "typed" in b:
                counts["complete"] += 1
                counts["typed_equal"] += int(a["typed"] == b["typed"])
                counts["blanks_equal"] += int(a.get("blank_nodes", 0) == b.get("blank_nodes", 0))
        result[x + "/" + y] = stats
    return result
