"""Replay receipts. Pass the output of oracle.py for independent answer checks."""
import gzip
import hashlib
import json
import statistics
import struct
import sys
from itertools import product
from pathlib import Path

ROOT = Path(__file__).parent
PIN = "f0e1bab2ed0a18f363f1822a88d76b5c5bc48df1da2b9f27f6c163798af606a2"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def requests(oracle):
    for p, o, answers in oracle:
        n = answers[0][0]
        count = hashlib.sha256(struct.pack("<QQ", n, 0)).hexdigest()
        for order, key in [(3, [p, o]), (5, [o, p])]:
            yield {"range": [order, key, 0, None]}, answers[0], None
            yield {"range": [order, key, 5000000, 5100000]}, answers[1], None
            yield {"seek": [order, key, 5000000]}, answers[2], None
            yield {"count": [order, key]}, [1, count], str(n)


def least(costs):
    # Independent exhaustive subset search for these two- and four-run panels.
    for take in product((False, True), repeat=len(costs)):
        n = sum(take)
        lookup = 16 * (1 + (n-1).bit_length()) if n else 0
        total = 48 if n else 0
        for keep, c in zip(take, costs):
            packed = c["wire"] - 32
            charge = lookup + (packed if keep else c["shared"])
            if 2*charge > 3*packed:
                break
            if keep:
                total += c["wire"]
        else:
            yield total, take, lookup


def check_run(panel, name, run, count, wider):
    label = name, count, wider
    build = run["build"]
    size = build["size"]
    require(build["input_rows"] == count, label)
    require(size["total"] == sum(size[k] for k in ("navigation", "framing", "replicas", "payload")), size)
    header, *proof = run["proof"]
    require(header["proof"] and header["size"] == size, label)
    oracle = panel["oracle"]
    rows = list(requests(oracle))
    require([q for q, _, _ in rows] == panel["queries"], label)
    directory = {tuple(x["po"]): x["bytes"] for x in proof[0]["extra"]["lists"]}
    require(sum(directory.values()) == size["replicas"], label)
    if name in ("cap", "early"):
        cert = run["certificate"]
        costs = cert["costs"]
        require([(c["key"], c["rows"]) for c in costs] ==
                [([p, o], out[0][0]) for p, o, out in oracle], label)
        require(min(least(costs)) == (cert["bytes"], tuple(cert["selected"]), cert["lookup"]), label)
        require(cert["bytes"] <= cert["budget"] == (size["total"] - cert["bytes"])//25, label)
        require(directory == {tuple(c["key"]): c["wire"] for c, use in
                              zip(costs, cert["selected"], strict=True) if use}, label)
    prices = {tuple(c["key"]): c["wire"]-32 for c in panel["runs"]["cap"]["certificate"]["costs"]}
    worst = 0
    for i, ((q, answer, scalar), event) in enumerate(zip(rows, proof, strict=True)):
        require(event["slot"] == i and event["scalar"] == scalar and
                [event["rows"], event["sha256"]] == answer, (label, i))
        if i % 4 == 0:
            order, key, _, _ = q["range"]
            ref = prices[tuple(key if order == 3 else key[::-1])]
            worst = max(worst, event["read_bytes"]/ref)
            if name in ("cap", "early"):
                require(event["read_bytes"]*2 <= ref*3, (label, i))
    groups = [["time"]]
    if wider:
        groups[0].extend(["rep1", "rep2", "rep3"])
        if name == "cap":
            groups.append(["pair0", "pair1", "pair2", "pair3"])
    fields = {"build", "rss", "proof"} | {r for group in groups for r in group}
    if name in ("cap", "early"):
        fields.add("certificate")
    require(set(run) == fields, label)
    elapsed = sum(build[k] for k in ("load_ns", "build_ns", "persist_ns"))
    for group in groups:
        times = []
        for batch in group:
            meta, *events = run[batch]
            require(not meta["proof"] and meta["size"] == size, label)
            for event, gold in zip(events, proof, strict=True):
                require(all(event[k] == gold[k] for k in
                            ("slot", "rows", "scalar", "fold", "read_bytes")), label)
            times.append(sum(e["ns"] for e in events)/1e6)
        print(name, group[0], len(directory), size["total"], round(1000*count/elapsed, 3),
              round(run["rss"]/2**20, 2), round(statistics.median(times), 4), round(worst, 6))
    return len(proof), len(proof)*sum(map(len, groups))


def main():
    raw = (ROOT/"runs.json.gz").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PIN, "receipt digest")
    panels = json.loads(gzip.decompress(raw))
    independent = None
    if len(sys.argv) == 2:
        independent = dict(map(json.loads, Path(sys.argv[1]).read_text().splitlines()))
    totals = []
    for scale, count in [("1m", 10**6), ("100m", 10**8)]:
        for suffix, divisor in [("", 128), ("-more", 200)]:
            key = scale + suffix
            panel = panels[key]
            runs = panel["runs"]
            require(set(runs) == ({"cap", "lists", "tier"} if suffix else
                                  {"cap", "lists", "single", "early"}), key)
            minimum = (count+divisor-1)//divisor
            require(runs["cap"]["certificate"]["stride"] == minimum, key)
            if independent is not None:
                require([r for r in independent[scale] if r[2][0][0] >= minimum] ==
                        panel["oracle"], key)
            print(key, "arm batch lists bytes Mrows/s RSS_MiB median_ms worst_ratio")
            for name, run in runs.items():
                totals.append(check_run(panel, name, run, count, bool(suffix)))
    require(tuple(map(sum, zip(*totals))) == (320, 1152), totals)


if __name__ == "__main__":
    main()
