#!/usr/bin/env python3
"""Compare the local fixed posting policies on the same ten independently checked bags."""
import posting_crossover_evidence as source
from corpus_deferred import ORDER, digest, encoded, fields, require, same, uint
from posting_envelope import envelope, tuning
from posting_receipts import checked_runs, cli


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
    runs = checked_runs(receipt, source.SETTINGS, source.ARMS, source.WORKERS)
    answers, prior = source.references()
    baseline = {(r["policy"], r["id"]): r for r in prior["union1"]["runs"]}
    for label, arms in runs.items():
        for arm, data in arms.items():
            for key, row in zip(ORDER, data["rows"], strict=True):
                work(row, arm, key, answers, baseline[arm.split("-")[-1], key])
            if label in prior:
                known = prior[label]
                reference = [r for r in known["runs"] if r["policy"] == arm]
                if receipt["original"]:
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


if __name__ == "__main__":
    cli(__doc__, source.capture, report)
