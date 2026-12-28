"""Reconstruct retained prefixes and test the effect on cost prediction."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import batches, variants
from traces import index, recorded, rebuild, side_info
from oracle import restrict, verify


def copies(edges, caps, actual_edges):
    complete = index(edges, caps)
    evidence, n = recorded(complete, caps)
    assert n == actual_edges
    degree = {k: len(v)-1 for k, v in complete.items()}
    yield "row", evidence, 0
    yield "degree", side_info(evidence, degree, False), len(degree)
    yield "dual", side_info(evidence, degree, True), len(degree)


def expanded(case):
    kind, name, arm, full, proof, edges, rows, base, caps, observed, probes, agree = case
    assert agree == 6 and observed == base and kind == "term"
    policies = [("role", caps, sum(caps.values()), 0)]
    for policy, evidence, side_count in copies(edges, caps, probes):
        views = rebuild(evidence, caps)
        new = {k: len(x)-1 for k, x in views.items()}
        assert views == restrict(full, new)
        assert all(n >= policies[-1][1][k] for k,n in new.items())
        policies.append((policy, new, sum(map(len, evidence.values())), side_count))
    for strategy, q in variants(rows):
        previous = None
        for policy, h, replies, degrees in policies:
            p, actual, unseen, extra = verify(q, full, proof, h, arm == "M")
            if previous:
                assert p.low >= previous.low and p.paired >= previous.paired and p.high <= previous.high
            previous = p
            yield dict(case=name, arm=arm, policy=policy, proposal=strategy,
                       base=base, actual=actual, paired=p.paired, unilateral=p.solo,
                       low=p.low, high=p.high, unseen=unseen, lookups=extra,
                       retained=replies, degree_fields=degrees, reconstructed=sum(h.values()))


def totals(items):
    agg = defaultdict(Counter)
    by_panel = defaultdict(list)
    for r in items:
        k = r['arm'] + "/" + r['policy']
        by_panel[k, r['case']].append(r)
        a, b, lo, hi = r["actual"], r["base"], r["low"], r["high"]
        agg[k].update(n=1, exact=int(lo == hi), cheaper=int(a < b),
                      certified=int(hi < b), more=int(a > b), warned=int(lo > b),
                      outside=r["unseen"], extra=r["lookups"], width=hi-lo,
                      safe=int(hi <= b), acceptable=int(a <= b),
                      safe_5=int(20*hi <= 21*b), acceptable_5=int(20*a <= 21*b))
    choice = defaultdict(Counter)
    for (k, name), group in by_panel.items():
        assert len(group) == 5
        b = group[0]["base"]
        # Retain the incumbent on ties. Never look at proposed execution cost to select.
        best = min(group, key=lambda v: v["high"])
        move = best["high"] < b
        chosen = best["actual"] if move else b
        promised = min(b, best["high"])
        truth = min([b] + [v["actual"] for v in group])
        assert truth <= chosen <= promised <= b
        for fam in ("any", name.split("-")[0]):
            choice[k + "/" + fam].update(n=1, baseline=b, switched=int(move),
                cheaper_available=int(truth < b), certified=promised, selected=chosen, hindsight=truth,
                entries=best["retained"], prefix_length=best["reconstructed"], degrees=best["degree_fields"])
    return dict(interval=agg, choose=choice)


def main():
    assert __debug__
    data, diag, out = map(Path, sys.argv[1:])
    items = [r for case in batches(data, diag) if case[0] == "term" for r in expanded(case)]
    assert len(items) == 79 * 2 * 5 * 4
    report = totals(items)
    out.mkdir()
    with (out / "receipt.tsv").open("x") as f:
        table = csv.DictWriter(f, fieldnames=list(items[0]), delimiter="\t", lineterminator="\n")
        table.writeheader()
        table.writerows(items)
    with (out / "cohort.json").open("x") as f:
        print(json.dumps(report, indent=2, sort_keys=True), file=f)
    for k, row in report['interval'].items():
        c = report["choose"][k+"/any"]
        print(k, row['safe'], row['exact'], row['certified'], row['warned'], row['extra'],
              c['baseline'], c['switched'], c['selected'], c['hindsight'])


if __name__ == "__main__":
    main()
