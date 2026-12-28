"""Cost-only rewrite audit. Counts are paired rounds, never durations."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from oracle import actual, corners, tapes, verify
from traces import index, recorded as purchase

EDGE = re.compile(r"<urn:tl:node:(\d+)> <urn:tl:predicate:(\d+)> <urn:tl:node:(\d+)> \.")


def read(path):
    with path.open(newline="", encoding="ascii") as f:
        yield from csv.DictReader(f, delimiter="\t")


def variants(p):
    p = list(dict.fromkeys(p))

    def salted(x):
        return hashlib.sha256(f"order-price-188|{x[0]}|{x[1]}".encode("ascii")).digest()

    xs, ys = [{v: i for i, v in enumerate(sorted({e[k] for e in p}))} for k in (0, 1)]
    yield "reversed", list(reversed(p))
    yield "source", sorted(p)
    yield "target", sorted(p, key=lambda e: (e[1], e[0]))
    yield "hashed", sorted(p, key=salted)
    yield "diagonal", sorted(p, key=lambda e: ((xs[e[0]] + ys[e[1]]) % max(len(xs), len(ys)), e))


def batches(data, diag):
    g = defaultdict(set)
    for line in (data / "graph.nt").read_text().splitlines():
        a, p, b = map(int, EDGE.fullmatch(line).groups())
        g[p].add((a, b))
    assert len(g) == 30 and sum(map(len, g.values())) == 5108
    tickets = defaultdict(list)
    for e, t in zip(read(data / "roster.tsv"), read(data / "truth.tsv"), strict=True):
        name = e["case"]
        assert (name, e["pos"]) == (t["case"], t["pos"]) == (name, str(len(tickets[name])))
        tickets[name].append((int(e["predicate"]), int(e["x"]), int(e["y"]), bool(int(t["value"]))))
    assert len(tickets) == 79 and sum(map(len, tickets.values())) == 2685
    obs = {(d["arm"], d["query"]): (int(d["events"]), int(d["rounds"]), int(d["edges"])) for d in read(diag)}
    assert len(obs) == 3318
    lexical = {v:i+1 for i, v in enumerate(sorted(range(1, 145), key=lambda n: f"urn:tl:node:{n}"))}
    terms = {v:i+1 for i, v in enumerate(sorted(range(1, 145), key=lambda n: f"<urn:tl:node:{n}>"))}
    for kind, rank in (("number", int), ("lexical", lexical.__getitem__), ("term", terms.__getitem__)):
        for name, slots in sorted(tickets.items()):
            p = slots[0][0]
            assert all(t[0] == p for t in slots)
            rows = [(rank(x), rank(y)) for _, x, y, _ in slots]
            edges = [(rank(a), rank(b)) for a, b in g[p]]
            full = tapes(edges, rows)
            for (_, s, t, yes), (x, y) in zip(slots, rows, strict=True):
                assert bool(full[0, x][-1][0] >> y & 1) == yes == bool(full[1, y][-1][0] >> x & 1)
            for arm in "PM":
                mixed = arm == "M"
                proof = corners(full, rows, mixed)
                base, caps = actual(rows, proof)
                recorded = [obs[arm, f + "-" + name] for f in "vwtiuz"]
                _, probes = purchase(index(edges, caps), caps)
                agree = sum(r == (2 * base, base, probes) for r in recorded)
                if kind == "term":
                    assert agree == 6, (name, arm, (2 * base, base, probes), recorded)
                yield kind, name, arm, full, proof, edges, rows, base, caps, recorded[0][1], probes, agree


def collect(data, diag):
    for kind, name, arm, full, proof, edges, rows, base, caps, observed, probes, agree in batches(data, diag):
        results = {}
        for strategy, q in variants(rows):
            assert set(q) == set(rows) and len(q) == len(set(q))
            price, target, new, look = verify(q, full, proof, caps, arm == "M")
            assert base + new <= 2 * target <= 4 * base
            low = max(price.low, (base + int(bool(price.solo)) + 1) // 2)
            high = min(price.high, 2 * base)
            assert low <= target <= high
            results[strategy] = (target, price, new, look)
            yield dict(order=kind, arm=arm, case=name, alternative=strategy, matching_forms=agree,
                       observed=observed, edges=probes, base=base, target=target, both=price.paired,
                       single=price.solo, lower=price.low, upper=price.high, low=low, high=high,
                       unseen=new, extra=look)
        assert results["source"] == results["target"]


def grade(items):
    assert len(items) == 79 * 3 * 2 * 5
    totals = defaultdict(Counter)
    for r in items:
        name = r["case"].split("-")[0]
        for variant in ("all", r["alternative"]):
            for fam in ("any", name):
                key = "/".join([r["order"], r["arm"], fam, variant])
                c = totals[key]
                b, a = r["base"], r["target"]
                c.update(cases=1, same=int(a == b), cheaper=int(a < b), worse=int(a > b),
                         inside=int(r["single"] == 0), exact=int(r["lower"] == r["upper"]),
                         cheap_proved=int(r["upper"] < b), worse_proved=int(r["lower"] > b),
                         safe=int(r["upper"] <= b), safe_5=int(20*r["upper"] <= 21*b),
                         covered_5=int(20*a <= 21*b), base=b, target=a,
                         lower=r["lower"], upper=r["upper"], unseen=r["unseen"], extra=r["extra"],
                         identical_trials=int(r["matching_forms"] == 6))
    return totals


def main():
    assert __debug__
    data, diag, output = map(Path, sys.argv[1:])
    items = list(collect(data, diag))
    report = grade(items)
    output.mkdir()
    with (output / "prices.tsv").open("x") as f:
        cols = list(items[0])
        table = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n")
        table.writeheader()
        table.writerows(items)
    with (output / "summary.json").open("x") as f:
        print(json.dumps(report, indent=2, sort_keys=True), file=f)
    for k, t in sorted(report.items()):
        if k.endswith("any/all"):
            print(k, dict(t))


if __name__ == "__main__":
    main()
