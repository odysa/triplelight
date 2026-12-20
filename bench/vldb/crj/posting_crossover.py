#!/usr/bin/env python3
"""Compare the local fixed posting policies on the same ten independently checked bags."""
import argparse
import gzip
from pathlib import Path
import sys

import posting_crossover_evidence as source
from corpus_deferred import ORDER, digest, encoded, fields, parse, require, same, sha, uint
from posting_envelope import envelope, tuning


def work(row, arm, key, answers, prior):
    names = source.metrics(arm)
    fields(row, (*names, "id", "policy", "typed"))
    require(row["id"] == key and row["policy"] == arm and same(row["typed"], answers[key]), "HDT answer or slot")
    require(all(uint(row[k]) for k in names) and row["counts"] == 0 and row["peak_bytes"] > 0
            and all(row[k] == prior[k] for k in source.dispatch.SHAPE), "counter or demand drift")
    e, edges, rounds = row["events"], row["edges"], row["rounds"]
    items = row.get("items", e)
    require(edges <= e and row["seeks"] == items, "unexpected seeks or edges")
    if "items" in row:
        require(items + row["reused"] == e and row["edge_items"] + row["reused_edges"] == edges
                and row["edge_items"] <= items and row["reused_edges"] <= row["reused"], "posting accounting")
    if "alpha" in row:
        require(row["alpha"] == source.active_price(arm), "price drift")
        price = row.get("alpha_max", row["alpha"])
        # A changing price leaves the historical per-item prices unknown.
        # Only charge a unit lower bound per funded item for balanced runs.
        minimum = max(1, row["alpha"])
        require(price >= minimum and rounds <= e <= 2 * rounds and items <= row["funded"]
                and rounds <= row["dual"] <= (1 + price) * rounds
                and e + minimum * row["funded"] <= 2 * row["dual"], "funding accounting")
    elif arm in source.MODELS or arm.startswith("memo-"):
        require(e == 2 * rounds, "logical rounds")
    else:
        require(items == 2 * rounds and row.get("sealed", 0) <= row["pairs"], "posting rounds")


def check(receipt):
    fields(receipt, ("settings", "original", "binary_sha256", "runs"))
    original = receipt["original"]
    require(type(original) is bool and same(receipt["settings"], source.SETTINGS), "protocol changed")
    workers, runs = receipt["binary_sha256"], receipt["runs"]
    require(workers.keys() == runs.keys() == source.ARMS.keys() and all(map(sha, workers.values()))
            and (not original or workers == source.WORKERS), "worker binding")
    answers, prior = source.references()
    issued = set()
    baseline = {(r["policy"], r["id"]): r for r in prior["union1"]["runs"]}
    for label, arms in source.ARMS.items():
        require(list(runs[label]) == list(arms), "missing or reordered arm")
        for arm in arms:
            data = runs[label][arm]
            fields(data, ("attempts_sha256", "dispatch_sha256", "rows"))
            for name in ("attempts_sha256", "dispatch_sha256"):
                h = data[name]
                require(sha(h) and h not in issued, "missing or reused receipt")
                issued.add(h)
            for key, row in zip(ORDER, data["rows"], strict=True):
                work(row, arm, key, answers, baseline[arm.split("-")[-1], key])
            if label in prior:
                known = prior[label]
                reference = [r for r in known["runs"] if r["policy"] == arm]
                if original:
                    require(data["attempts_sha256"] == known["inputs"][arm] and same(data["rows"], reference),
                            "prior receipt mismatch")
                else:
                    require(all(same(counts(a), counts(b)) for a, b in zip(reference, data["rows"], strict=True)),
                            "reproduction differs from frozen counters")
    return runs


def counts(row):
    return {k: v for k, v in row.items() if k not in ("peak_bytes", "policy")}


def compare(left, right):
    memory = {}
    drift = []
    for a, b in zip(left, right, strict=True):
        if not same(counts(a), counts(b)):
            drift.append(a["id"])
        memory[a["id"]] = b["peak_bytes"] - a["peak_bytes"]
    return dict(counter_differences=drift, peak_delta_bytes=memory,
                peak_increases=[k for k, n in memory.items() if n > 0])


def model(runs, side):
    def rows(label, strategy):
        return runs[label][strategy + "-" + side]["rows"]

    alternatives = {"memo": "union1", "union": "union1", "seal": "seal1",
                    "weighted1": "price1", "weighted4": "price1", "weighted16": "price1"}
    queries, extended = {}, {}
    for i, key in enumerate(ORDER):
        q = {}
        for strategy, label in alternatives.items():
            row = rows(label, strategy)[i]
            q[row["policy"]] = [row["events"], row["items"]]
        queries[key] = q
        b = rows("balance1", "balanced")[i]
        extended[key] = {**q, b["policy"]: [b["events"], b["items"]]}
    repeats = {}
    for left, right, arm in (("union1", "seal1", "union"), ("seal1", "arena1", "union"),
                             ("seal1", "arena1", "seal")):
        repeats[f"{left}/{right}/{arm}"] = compare(rows(left, arm), rows(right, arm))
    for left, right in (("union", "arena"), ("seal", "arena-seal")):
        repeats[f"arena1/{left}/{right}"] = compare(rows("arena1", left), rows("arena1", right))
    return dict(fixed=envelope(queries), with_balanced=envelope(extended), tuning=tuning(queries, side),
                matched_repeats=repeats)


def report(receipt):
    runs = check(receipt)
    totals = {}
    for label, arms in runs.items():
        for arm, data in arms.items():
            rows = data["rows"]
            fields = [k for k in source.metrics(arm) if k not in ("alpha", "alpha_max", "peak_bytes")]
            totals[f"{label}/{arm}"] = dict(
                checked=len(rows), checked_rows=sum(r["typed"][0] for r in rows),
                peak_bytes=max(r["peak_bytes"] for r in rows),
                work={k: sum(r[k] for r in rows) for k in fields})
    return dict(format="posting-crossover-v1", receipt_sha256=digest(encoded(receipt)),
                revisions=source.REVISIONS if receipt["original"] else None,
                totals=totals, models={m: model(runs, m) for m in source.MODELS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("pack", "capture"):
        p = commands.add_parser(name)
        for flag in ("source", "store", "workers", "private"):
            p.add_argument("--" + flag, type=Path, required=True)
        p.add_argument("ledger", type=Path)
    p = commands.add_parser("report")
    p.add_argument("ledger", type=Path)
    p.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.command != "report":
        require(not args.ledger.exists(), "choose a new ledger")
        receipt = source.capture(args)
        check(receipt)
        with args.ledger.open("xb") as out:
            out.write(gzip.compress(encoded(receipt), mtime=0))
        return
    raw = gzip.decompress(args.ledger.read_bytes())
    receipt = parse(raw)
    require(encoded(receipt) == raw, "noncanonical projection")
    result = encoded(report(receipt))
    if args.verify:
        require(args.verify.read_bytes() == result, "crossover report drift")
    else:
        sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
