"""Evaluate one-key directory covers and emit anonymous aggregate receipts."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from audit_pack import require
from paired_cover import Cover, bounded, column, coverage, optimum
from paired_geometry import capture, small, sparse, wanted
from paired_report import CALLS, comparison, labels, replay, signature
from paired_route import CAP
from paired_scope import MANIFEST, pinned
from paired_witness import actual, triples, verify

LIMIT = 8


def measure(columns, call):
    a, b = columns
    pos = Cover(0, (bytearray([1]) * len(a), bytearray(len(b))))
    osp = Cover(0, (bytearray(len(a)), bytearray([1]) * len(b)))
    base = pos.physical(columns).score(call)
    other = osp.physical(columns).score(call)
    floor = optimum(columns, call)
    stripe = optimum(columns, call, CAP)
    feasible = min(c.physical(columns).score(call) for c in (floor, stripe))
    exact, peak, states = bounded(columns, call)
    reads = exact.physical(columns)
    require(floor.charge <= exact.charge == reads.score(call) <= feasible <= stripe.charge <= min(base, other),
            "directory bracket violated")
    edges = duplicate = 0
    left, right = exact.chosen
    for i, j in coverage(columns):
        require(left[i] or right[j], "missed possible subject")
        edges += 1
        duplicate += left[i] & right[j]
    prices = dict(pos=base, osp=other, best=min(base, other), uncapped=floor.charge, striped=stripe.charge,
                  feasible=feasible, exact=exact.charge)
    activity = dict(edges=edges, double_cover=duplicate, states=states, pos_candidates=len(a),
                    osp_candidates=len(b), pos_frames=sum(left),
                    osp_frames=sum(right), mixed=int(any(left) and any(right)),
                    payload=reads.payload, calls=reads.calls)
    return exact, peak, prices, activity


def aggregate(rows, weights):
    def total(field):
        result = Counter()
        for k, row in rows.items():
            for name, n in row[field].items():
                result[name] += n * weights[k]
        return result

    def scores(name):
        return [row["prices"][name] for k, row in rows.items() for _ in range(weights[k])]

    return dict(uses=sum(weights.values()), price=total("prices"), activity=total("activity"),
                versus_whole=comparison(scores("best"), scores("exact")),
                versus_fixed=comparison(scores("striped"), scores("exact")),
                versus_feasible=comparison(scores("feasible"), scores("exact")))


def run(pool, axes, tables, proof, words, samples):
    pos, _ = tables
    checked = small(pos, tables, LIMIT)
    frequency = Counter(k for case in pool if "resolved" in labels(case, tables) for k in wanted(case)[0])
    distinct = Counter(pos.keys())
    cases = {c: {} for c in CALLS}
    verified = {c: Counter() for c in CALLS}
    hist = {c: Counter() for c in CALLS}
    subjects = []
    for key in sorted(pos):
        ids = tuple(words[w] for w in key)
        columns = [column(axes[r], tables[r][key[r:]].first, triples(samples[r][0][key[r:]]), ids, r)
                   for r in (0, 1)]
        if key in checked:
            rows = actual(key, words, tables, samples)
            require(len(rows[0]) == pos[key].hi - pos[key].lo, "invalid POS cardinality")
            subjects.append(rows)
        for call in CALLS:
            exact, peak, prices, activity = measure(columns, call)
            hist[call][peak] += 1
            if key in checked:
                redundant = verify(rows, columns, exact, call)
                verified[call].update(keys=1, subjects=len(rows[0]), double_read_subjects=redundant,
                                      mixed=activity["mixed"], wins=int(prices["exact"] < prices["best"]),
                                      masks=1 << sum(map(len, columns)))
            cases[call][key] = dict(prices=prices, activity=activity, peak=peak,
                                    chosen=[sha256(x).hexdigest() for x in exact.chosen])
    sample = dict(limit=LIMIT, distinct_frames=[len(payloads) for _, payloads in samples],
                  requested_frames=[sum(tables[r][k[r:]].stop - tables[r][k[r:]].first for k in checked)
                                    for r in (0, 1)], subjects_sha256=signature(subjects))
    reports = []
    for c in CALLS:
        reports.append(dict(call=c, records_sha256=signature(list(cases[c].values())),
                            peak_frontier=hist[c], sample=verified[c],
                            distinct=aggregate(cases[c], distinct), frequency=aggregate(cases[c], frequency)))
    return dict(manifest=MANIFEST, proof=proof, cap=CAP, sample=sample, prices=reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    corpus = pinned(args.source)
    native, groups, evidence = capture(corpus, args.store)
    data = sparse(args.store, groups, evidence, LIMIT)
    whole = replay(corpus, args.receipts, native, groups, evidence)
    fences = run(corpus, native, groups, evidence, *data)
    for name, result in (("whole", whole), ("fences", fences)):
        (args.output / (name + ".json")).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
