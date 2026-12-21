#!/usr/bin/env python3
"""Check typed results using a Python evaluator for the fixed-predicate WDBench cohort.

Read only the immutable graph, query corpus and candidate roster. During
evaluation no query answers are passed to the resolver or index reader.
"""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import ExitStack
from functools import lru_cache
from itertools import islice
from pathlib import Path

from audit_pack import LIMITS, STORE, SUPPORT, encoded, parse, require
from packed_compare import checked_outcomes, unpack, validate
from packed_components import components
from packed_dispatch import shape, triples
from packed_matrix import COHORT
from packed_oracle import Index
from packed_terms import lookup, typed
from prepare import cases, digest, manifest
from run import TRIPLES


class Prefix:
    """An exact slice of checked rows, ordered by the final ID or ID pair."""

    def __init__(self, index, read, key):
        self.key = key
        self.read = read
        self.index = index
        fences = range(index.blocks)
        n = len(key)

        def prefix(i):
            return index.entry(i)[:n]

        self.first = bisect_left(fences, key, key=prefix)
        end = bisect_right(fences, key, lo=self.first, key=prefix)
        self.stop = min(end + 1, index.blocks)

    def pages(self):
        return self.stop - self.first

    def scan(self):
        n = len(self.key)
        for page in range(self.first, self.stop):
            for row in self.read(self.index, page):
                if row[:n] > self.key:
                    return
                if row[:n] == self.key:
                    yield row[n:]

    def seek(self):
        """A forward-only lower bound among this prefix's single-ID rows."""
        require(len(self.key) == 2, "seeks require a two-key prefix")
        a, b = self.key
        page = self.first
        frame = None
        at = 0

        def next_id(x):
            nonlocal page, frame, at
            if page >= self.stop:
                return None
            want = (a, b, x)
            if frame is None or frame[-1] < want:
                if frame is not None:
                    page += 1
                page = bisect_left(range(self.index.blocks), want, lo=page, hi=self.stop,
                                   key=lambda i: self.index.entry(i)[:3])
                if page == self.stop:
                    return None
                frame = self.read(self.index, page)
                at = 0
            at = bisect_left(frame, want, lo=at)
            row = frame[at]
            return row[2] if row[:2] == self.key else None
        return next_id


def intersection(tails):
    if len(tails) == 1:
        for value, in tails[0].scan():
            yield value
        return
    seek = [tail.seek() for tail in sorted(tails, key=Prefix.pages)]
    minimum, agreeing, i = 1, 0, 0
    while True:
        found = seek[i](minimum)
        if found is None:
            return
        if found > minimum:
            agreeing = 0
            minimum = found
        agreeing += 1
        if agreeing == len(seek):
            yield minimum
            minimum += 1
            agreeing = 0
        i = (i + 1) % len(seek)


def solve(atoms, head, prefix):
    """Bind a whole variable at a time. Repeated variables must agree."""
    def visit(remaining, env):
        if not remaining:
            yield tuple(env[var] for var in head)
            return
        anchors = {}
        free = []
        for i, (s, p, o) in enumerate(remaining):
            left, right = env.get(s, s), env.get(o, o)
            if isinstance(left, str) and isinstance(right, str):
                free.append((i, left, right, prefix("pso", p)))
            elif isinstance(left, str):
                anchors.setdefault(left, []).append((i, prefix("pos", p, right)))
            elif isinstance(right, str):
                anchors.setdefault(right, []).append((i, prefix("pso", p, left)))
            elif prefix("pso", p, left).seek()(right) != right:
                return
        diagonal = [edge for edge in free if edge[1] == edge[2]]
        if anchors and not diagonal:
            var, inputs = min(anchors.items(), key=lambda pair: min(t.pages() for _, t in pair[1]))
            consumed = {i for i, _ in inputs}
            rest = [atom for i, atom in enumerate(remaining) if i not in consumed]
            for value in intersection([t for _, t in inputs]):
                yield from visit(rest, {**env, var: value})
        elif free:
            i, s, o, source = min(diagonal or free, key=lambda edge: edge[3].pages())
            rest = remaining[:i] + remaining[i + 1:]
            for x, y in source.scan():
                if s != o or x == y:
                    yield from visit(rest, {**env, s: x, o: y})
        else:
            yield tuple(env[var] for var in head)
    return visit(atoms, {})


def bound(groups, prefix, cap):
    """Count independent components up to the remaining product threshold.

    A threshold hit supplies a lower bound. Check later factors even
    after crossing the cap, since a later zero annihilates the product.
    """
    product = 1
    factors = []
    for group in groups:
        limit = cap // product + 1
        count = sum(1 for _ in islice(solve(group, (), prefix), limit))
        factors.append({"at_least" if count == limit else "rows": count})
        product *= count
        if product == 0:
            break
    return product, factors


def roster(source, public):
    validate(public)
    require(digest(encoded(public["shapes"])) == COHORT, "unknown pair cohort")
    population = cases(source, "full")
    require(digest(encoded(manifest(population, "full"))) == SUPPORT["full_manifest_sha256"], "unknown corpus")
    cohort = [case for case in population if shape(case) in ("single", "multi")]
    require({c.key: shape(c) for c in cohort} == public["shapes"], "changed case roster")
    verified = {}
    for arm, entries in public["attempts"].items():
        rows = unpack(entries, public["shapes"], arm.startswith("http."))
        verified[arm] = checked_outcomes(rows, public["shapes"])
    return cohort, verified


def run(args):
    raw = args.dispatch.read_bytes()
    cohort, verified = roster(args.source, parse(raw))
    selected = [c for c in cohort if args.all or any(isinstance(arm[c.key], list) for arm in verified.values())]
    require(digest((args.store / "MANIFEST").read_bytes()) == STORE, "unknown WDBench base")
    words = set()
    for case in selected:
        for s, p, o in triples(case):
            require(p.startswith(b"<"), "requires constant predicates")
            words.update(x for x in (s, p, o) if not x.startswith(b"?"))
    dictionary = args.store / "dictionary.unified"
    ids, identity = lookup(dictionary, words)

    def term(x):
        return x[1:].decode("ascii") if x.startswith(b"?") else ids[x]

    results = {}
    report = dict(format="wdbench-pos-pso-v1", dispatch_sha256=digest(raw), cohort_sha256=COHORT,
                  base_sha256=STORE, directories={"dictionary": identity}, scope="pairs" if args.all else "completed",
                  selected=len(selected), cases=results)
    args.output.touch(exist_ok=False)
    bags = {}
    labels = set()
    with ExitStack() as stack:
        indexes = {name: Index(args.store / name, stack) for name in ("pos", "pso")}
        for name, index in indexes.items():
            require(index.count == TRIPLES and index.magic == b"RDFIDX05", "expected the V5 graph")
            report["directories"][name] = index.identity

        @lru_cache(maxsize=512)
        def read(index, frame):
            return index.read(frame)

        @lru_cache(maxsize=2048)
        def prefix(name, *key):
            return Prefix(indexes[name], read, key)

        for case in selected:
            head = sorted(case.variables)
            cap = LIMITS["max_rows"]
            before = read.cache_info().misses
            groups = [[tuple(map(term, t)) for t in group] for group in components(triples(case))]
            result = results[case.key] = {}
            count = None
            if len(groups) > 1:
                count, result["factors"] = bound(groups, prefix, cap)
            if count is None or 0 < count <= cap:
                atoms = [t for group in groups for t in group]
                bag = list(islice(solve(atoms, head, prefix), cap + 1))
                require(count is None or count == len(bag), "independent product count mismatch")
                count = len(bag)
            else:
                bag = []
            result["decodes"] = read.cache_info().misses - before
            if count > cap:
                result["at_least"] = count
            else:
                result.update(rows=len(bag), kinds=Counter(str(x >> 60) for row in bag for x in row))
                if set(result["kinds"]) <= {"1", "2", "3"}:
                    bags[case.key] = head, bag
                    labels.update(i for row in bag for i in row if i >> 60 != 2)
                else:
                    result["unsupported"] = "inline or non-dictionary ID"
            args.output.write_bytes(encoded(report))
            print(case.key, result, flush=True)
    decoded, repeated = lookup(dictionary, labels, reverse=True)
    require(repeated == identity, "dictionary changed")
    for key, (head, bag) in bags.items():
        results[key]["typed"] = typed(head, bag, decoded)
    checks = report["checks"] = {}
    mismatch = False
    for arm, records in verified.items():
        totals = Counter()
        for key, outcome in records.items():
            if isinstance(outcome, list):
                proof = results[key]
                if "typed" in proof:
                    status = "match" if outcome == proof["typed"] else "mismatch"
                else:
                    status = "size_only" if outcome[0] == proof.get("rows") else "mismatch"
                mismatch |= status == "mismatch"
            else:
                status = outcome
            totals[status] += 1
        checks[arm] = totals
    args.output.write_bytes(encoded(report))
    require(not mismatch, "typed answer mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "store", "dispatch", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--all", action="store_true", help="also bound incomplete queries at 100001 rows")
    run(parser.parse_args())
