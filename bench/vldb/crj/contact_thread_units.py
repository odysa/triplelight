"""Derive every suspended list and its ordering cost from paid discoveries alone."""

import argparse
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

from contact_demo import require
from contact_memory import accounting
from contact_memory_model import Receipts
from contact_memory_units import FRONTIERS
from contact_mixed_units import compare
import contact_park_model as model
from contact_park_units import collect
from contact_rent_yago import archive, read
import contact_thread as study

CASES = dict(model.CASES, weave=(12, 120))
PLANS = tuple(k.removeprefix("contact-") for k in study.ARMS)


def graph(name, n):
    if name != "weave":
        return model.graph(name, n)
    left, right, edges = model.graph("braid", n)
    x, y, z = n + 4, n + 5, n + 6
    edges.remove((n + 2, y))
    edges.remove((5, x))
    edges.extend([(5, y), (n + 2, x)])
    for j, t in enumerate(right):
        if (j // 3) % 4 == 2:
            edges.remove((y, t))
            edges.append((z, t))
    return left, right, edges


def costs(name, n, park):
    if name == "weave":
        return 10 * n + 8, 2 * n if park else n + 3 * n // 4 + (n - 2) * n // 2
    return model.formula(name, n, park)


class Audit(Receipts):
    """A separate list observer with no saved scan, deadlines or order data from Rust."""

    def __init__(self, left, right):
        super().__init__()
        self.left = left
        self.positions = {s: i for i, s in enumerate(left)}
        self.right = {t: j for j, t in enumerate(right)}
        self.first = {}
        self.buckets = {}
        self.labels = {}
        self.reverse = defaultdict(set)
        self.empty = set()
        self.closed = set()
        self.ready = defaultdict(list)
        self.counters = Counter()
        self.current = None

    def event(self, pair, reverse, k, y, done=False):
        super().event(pair, reverse, k, y, done)
        s, t = pair
        if reverse:
            if k == 1 and y:
                self.buckets[t] = self.labels.setdefault(y, len(self.labels))
            if y:
                self.reverse[t].add(y)
            if done:
                self.empty.add(t)
        elif k == 1:
            self.first[s] = y

    def cell(self, pair):
        super().cell(pair)
        self.current = pair
        jobs = self.ready.pop(pair[0], [])
        if not jobs:
            return
        self.counters["drains"] += 1
        if jobs == sorted(jobs):
            return
        for shift in range(0, 32, 2):
            digits = {((g * 65536 + j + 1) >> shift) & 3 for g, j in jobs}
            if len(digits) > 1:
                self.counters["passes"] += 1
                self.counters["moved"] += len(jobs)

    def verdict(self, label):
        super().verdict(label)
        s, t = self.current
        if t in self.empty or t in self.closed:
            return
        seen = self.reverse[t]
        later = [u for u in self.left[self.positions[s] + 1 :] if self.first[u]]
        missing = [
            u for u in later if not (u in seen or self.first[u] == t or self.first[u] in seen)
        ]
        if len(missing) == 1 and len(later) > 1:
            self.closed.add(t)
            self.ready[missing[0]].append((self.buckets[t], self.right[t]))
            self.counters["posted"] += 1


@cache
def replay(name, n, column, policy, cut=None):
    left, right, edges = graph(name, n)
    trace = Audit(right, left) if column else Audit(left, right)
    proof, stats = model.simulate(
        name,
        n,
        column,
        "park" if policy == "thread" else policy,
        cut,
        trace,
        fixture=(left, right, edges),
    )
    if policy != "mixed":
        require(trace.counters["posted"] == stats["park_count"], "missed a suspended column")
        require(cut is not None or not trace.ready, "jobs past final row")
    return proof, stats, trace.counters


def expected(rows):
    for name, sizes in CASES.items():
        cuts = {
            row["receipt"]["peak_bytes"] - loss
            for row in rows
            if len(sizes) > 1
            and row["family"] == name
            and row["n"] == max(sizes)
            and not row["column"]
            and row["limit"] is None
            for loss in (0, 1)
        }
        for p in PLANS:
            for n in sizes:
                for c in (False, True):
                    yield name, n, c, p, None
            for cap in cuts:
                yield name, max(sizes), False, p, cap


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong worker")
    require(set(data["runs"]) == set(FRONTIERS), "wrong directories")
    totals = Counter()
    receipts = {}
    prior = read(study.PRIOR / "units.json.gz")
    for layout, records in data["runs"].items():

        def identity(r):
            return r["family"], r["n"], r["column"], r["receipt"]["contact_policy"], r["limit"]

        references = {identity(r): r["receipt"] for r in prior["runs"][layout]}
        seen = set()
        for row in records:
            key = identity(row)
            name, n, column, policy, cap = key
            d = row["receipt"]
            require(key not in seen, "repeated control")
            seen.add(key)
            if key in references:
                require(d == references[key], "an old control changed")
            require(
                d["frontier"] == FRONTIERS[layout] and d["inverse"] == column, "different search"
            )
            require(0 < d["peak_bytes"] <= (cap or 16 << 20), "over budget")
            require(not d["contact_index_declined"], "unfunded roster")
            accounting(d, 16)
            study.counters(d)
            cut = d["events"] if d["fallback"] else None
            require(cut is None or cap is not None, "unexpected refusal")
            proof, stats, radix = replay(name, n, column, policy, cut)
            compare(d, proof, stats)
            if policy != "mixed":
                for k in study.old.COUNTERS:
                    require(d["park_" + k] == stats["park_" + k], f"wrong {k}")
            if policy == "thread":
                for k in ("drains", "passes", "moved"):
                    require(d["thread_" + k] == radix[k], f"wrong radix {k}")
            totals["refused" if d["fallback"] else "complete"] += 1
            if d["fallback"]:
                continue
            common = name, n, column
            require(
                receipts.setdefault(common, d["paid_sha256"]) == d["paid_sha256"], "event drift"
            )
            opt = model.optimum("braid" if name == "weave" else name, n)
            require(opt <= d["events"] <= 2 * opt, "bad competitive ratio")
            if not column:
                require(
                    (d["events"], d["pairs"]) == costs(name, n, policy != "mixed"), "wrong cost"
                )
        require(seen == set(expected(records)) and set(references) <= seen, "missing controls")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", type=Path, nargs=3, metavar=("CONTROL", "ORDERED", "LIMITED"))
    args = parser.parse_args()
    if args.capture:
        runs = {k: list(collect(p)) for k, p in zip(FRONTIERS, args.capture, strict=True)}
        archive(dict(source=study.SOURCE, tree=study.TREE, runs=runs), args.archive)
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
