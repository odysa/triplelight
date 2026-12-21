"""Reconstruct native weighted cover inputs and check each decision and scalar."""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path

from .capture_weighted import FIXTURES, MODES, ORDERS
from .producer import _bindings
from .traces import _expect, check
from .walks import Snapshot, term


def _graph(data, overlap):
    ids = {value: term(int(index)) for index, value in data["dictionary"].items()}
    unique = set(ids.values())
    if not 0 < len(unique) == len(data["dictionary"]) or 0 in unique:
        raise ValueError("ambiguous term dictionary")
    triples = [tuple(row) for row in data["triples"]]
    if len(set(triples)) != len(triples) or any(term(x) not in unique for row in triples for x in row):
        raise ValueError("inconsistent RDF graph")

    def iri(local):
        return ids["<urn:" + local + ">"]

    if overlap:
        patterns = ([("k", "A"), ("q", "yes"), ("owner", "?u")],
                    [("k", "B"), ("name", "?v")])
    else:
        patterns = ([("a", "A"), ("b", "B"), ("c", "C"), ("left", "?l")],
                    [("d", "D"), ("right", "?r")])
    names = []
    for root, predicates in zip(("s", "t"), patterns, strict=True):
        names.append(dict(root=root, patterns=[
            ("?" + root, iri(p), v if v.startswith("?") else iri(v)) for p, v in predicates]))
    graph = Snapshot({x for s, _, t in triples for x in (s, t)},
                     [(s, t) for s, p, t in triples if p == iri("edge")])
    return graph, names, triples, unique


def _input(data, ordinal, sweep, factors, plan):
    overlap = 8 <= ordinal < 12
    # On example, the inverse rewrite swaps original path roles. On
    # overlap it preserves the roles and changes the answer.
    swap = 2 <= ordinal < 4
    column = sweep == "column"
    inverse = (swap or 10 <= ordinal < 12) ^ column
    graph, patterns, triples, ids = _graph(data, overlap)
    if swap ^ column:
        patterns.reverse()
    ungrouped = []
    distinct = []
    for field, pattern in zip(("source", "target"), patterns, strict=True):
        roots, weights = (factors[field + suffix] for suffix in ("_ids", "_weights"))
        entries = [list(pair) for pair in zip(roots, weights, strict=True)]
        _, values = _bindings(dict(**pattern, entries=entries, mass=sum(weights)), triples, ids)
        ungrouped.append(values)
        distinct.append(roots)
    n, m = map(len, distinct)
    bag_size = len(ungrouped[0]) * len(ungrouped[1])
    closure = graph.closure(distinct[0], True, inverse)
    scalar = sum(t in closure[s] for s, t in product(*ungrouped))
    _expect(scalar, factors["count"], "bag count")
    fields = dict(outcome="Accepted", operator="ColumnFirst" if column else "RowFirst",
                  shape="rectangle", rows=n * m, inputs=[m, n] if column else [n, m])
    for key, value in fields.items():
        _expect(value, plan[key], "plan " + key)
    return graph, distinct, bag_size, scalar, inverse


def _case(data, ordinal, sweep, mode, factors, stats, plan, log, trace):
    graph, distinct, bag_size, scalar, inverse = _input(data, ordinal, sweep, factors, plan)
    n, m = map(len, distinct)
    reverse = m < n or (m == n and mode == "cover-reverse")
    pairs = list(product(*distinct))
    batch = dict(pairs=pairs, plus=True, inverse=inverse)
    summary = check(graph, batch, trace, mode, log)
    fields = dict(eligible=True, fallback=False, plus=True, inverse=inverse,
                  rectangle_cover="reverse" if reverse else "forward", rows=bag_size,
                  sources=n, targets=m, pairs=n * m, matching_probes=0, matching_passes=0,
                  seeks=len(trace["events"]), edges=sum(e[6] is not None for e in trace["events"]))
    for key, value in fields.items():
        _expect(value, log[key], "dispatch " + key)
    for key, value in dict(count=scalar, sources=n, targets=m, bulk=0, scanned=n * m).items():
        _expect(value, stats[key], "stats " + key)
    return dict(count=scalar, inverse=inverse, rows=bag_size, dimensions=[n, m], **summary)


def validate(root, *, checker=_case, extra=(), modes=MODES, key="rectangle_cover"):
    hashes = {}

    def read(name, receipt=False):
        data = (root / name).read_bytes()
        if receipt:
            hashes[name] = hashlib.sha256(data).hexdigest()
        return [json.loads(line) for line in data.splitlines()]

    records = {}
    for label in (*FIXTURES, *extra):
        (records[label],) = read(label + ".all.json", True)
    receipts = []
    for sweep, mode in product(ORDERS, modes):
        stem = f"{mode}-{sweep}."
        dispatch = read(stem + "dispatch")
        active = [r for r in dispatch if not r["fallback"] and r["eligible"] and not r["trace_omitted"]]
        aligned = [(d, t) for d, t in zip(active, read(stem + "trace", True), strict=True)
                   if key in d]
        plans = [p for p in read(stem + "jsonl") if p["shape"] == "rectangle"]
        trials = zip(read(stem + "factors", True), read(stem + "stats", True),
                     plans, aligned, strict=True)
        names = ["example"] * 4 + ["three-two"] * 2 + ["two-three"] * 2 + ["overlap"] * 4
        names.extend(label for label in extra for _ in range(2))
        for index, (label, trial) in enumerate(zip(names, trials, strict=True)):
            factors, stats, plan, (log, trace) = trial
            expected = checker(records[label], index, sweep, mode, factors, stats, plan, log, trace)
            if index % 2 and receipts[-1]["test"] != expected:
                raise ArithmeticError("raw and decoded trials disagree")
            receipts.append(dict(sweep=sweep, graph=label, ordinal=index, raw_ids=bool(index % 2),
                                 test=expected))
    return dict(sha256=hashes, results=receipts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    print(json.dumps(validate(parser.parse_args().private), indent=2, sort_keys=True))
