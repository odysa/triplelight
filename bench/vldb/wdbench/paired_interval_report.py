"""Replay bounded WDBench covers using monotone deques and independent dual checks."""
import argparse
from array import array
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_pack import require
from paired_cover import column
from paired_dual import certify
from paired_fences import LIMIT, measure
from paired_geometry import capture, small, sparse
from paired_interval import solve
from paired_report import CALLS, signature
from paired_route import CAP
from paired_scope import MANIFEST, pinned
from paired_witness import actual, triples, verify

ORIGINAL = "daa8d3fa042b7fb478e0250cd345f42f0c2d0ae4702897dc645c9897dfb83e01"


def masks(route):
    return [sha256(v).hexdigest() for v in route.chosen]


def inspect(columns, call, witness):
    legacy, peak, prices, activity = measure(columns, call)
    old = dict(prices=prices, activity=activity, peak=peak, chosen=masks(legacy))
    weights = array("Q")
    packed = solve(columns, call, emit=weights.append)
    plain = solve(columns, call, packed=False, trace=False)
    require(packed.score == plain.score == legacy.charge, "incompatible optimum")
    trace = packed.cover
    checks = certify(columns, trace, weights, call)
    cost = trace.physical(columns)
    counts = dict(price=packed.score, calls=cost.calls, payload=cost.payload, checked_calls=checks,
                  positive_dual=sum(x > 0 for x in weights), dual=sum(weights),
                  mask_ties=int(trace.chosen != legacy.chosen),
                  more_calls=max(0, cost.calls - activity["calls"]),
                  fewer_calls=max(0, activity["calls"] - cost.calls))
    if witness is not None:
        counts.update(sample=1, subjects=len(witness[0]), repeated=verify(witness, columns, trace, call))
    if sys.byteorder != "little":
        weights.byteswap()
    return old, dict(counts=counts, masks=masks(trace), dual_sha256=sha256(weights).hexdigest(),
                     stats=packed.stats)


def combine(rows, old):
    expected = old["distinct"]
    totals, maxima = Counter(), Counter()
    for record in rows:
        totals.update(record["counts"])
        for key, value in record["stats"].items():
            maxima[key] = max(maxima[key], value)
            if key not in ("peak", "reserved", "gap_peak"):
                totals[key] += value
        totals["trace_bytes"] += (record["stats"]["bits"] + 7) // 8
    require(totals["price"] == expected["price"]["exact"] and totals["edges"] == expected["activity"]["edges"]
            and totals["subjects"] == old["sample"]["subjects"], "inconsistent replay totals")
    return dict(call=old["call"], rows_sha256=signature(rows), keys=len(rows), totals=totals,
                maxima=maxima, parent_records=expected["activity"]["states"])


def evaluate(source, axes, tables, proof, words, samples):
    raw = source.read_bytes()
    require(sha256(raw).hexdigest() == ORIGINAL, "unexpected baseline")
    old = json.loads(raw)
    require(old["manifest"] == MANIFEST and old["proof"] == proof and old["cap"] == CAP, "different geometry")
    pos, _ = tables
    checked = small(pos, tables, LIMIT)
    records = {c: [] for c in CALLS}
    anchors = {c: [] for c in CALLS}
    witnesses = []
    for key in sorted(pos):
        ids = tuple(words[w] for w in key)
        columns = [column(axes[r], tables[r][key[r:]].first, triples(samples[r][0][key[r:]]), ids, r)
                   for r in (0, 1)]
        witness = actual(key, words, tables, samples) if key in checked else None
        if witness is not None:
            witnesses.append(witness)
        for call in CALLS:
            first, second = inspect(columns, call, witness)
            anchors[call].append(first)
            records[call].append(second)
    require(signature(witnesses) == old["sample"]["subjects_sha256"], "different private posting witness")
    prices = []
    for call, baseline in zip(CALLS, old["prices"], strict=True):
        require(baseline["call"] == call and signature(anchors[call]) == baseline["records_sha256"],
                "incompatible private baseline records")
        prices.append(combine(records[call], baseline))
    return dict(manifest=MANIFEST, baseline=ORIGINAL, cap=CAP, prices=prices)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    native, groups, evidence = capture(corpus, args.store)
    data = sparse(args.store, groups, evidence, LIMIT)
    report = evaluate(args.baseline, native, groups, evidence, *data)
    print(json.dumps(report, indent=2, sort_keys=True))
