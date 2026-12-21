#!/usr/bin/env python3
"""Compare matched WDBench posting runs with earlier exact prefix, posting and mixed-price cuts."""
import argparse
from fractions import Fraction
from pathlib import Path
import sys

import corpus_cohort as cohort
from corpus_pack import RESULTS, digest, encoded, parse, pinned, require
from corpus_price_range import Panel
import corpus_v3 as review
from corpus_v3_robust import exact, PRICES

CUTS = RESULTS / "crj-posting-oracle"
HASHES = {
    "wdbench.jsonl": "9f8e6f8106298eff3478afd84b2fcbcff940c3729db6f69f8f48eae8c13e6be1",
    "mixed/wdbench.jsonl": "0921af07e9029f76b180fedc864b95546d0957b652b5b4e2140260640165fdbf",
}
MODELS = ("paired", "meeting")
SHAPE = ("rows", "sources", "targets", "pairs")
COUNTERS = ("events", "items", "edges", "edge_items", "reused", "reused_edges", "rounds")
LABELS = ("events", "1", "4", "16", "items")


def read(path):
    raw = (CUTS / path).read_bytes()
    require(digest(raw) == HASHES[path], "offline receipt identity")
    return [parse(line) for line in raw.splitlines()]


def optimum(row):
    proof = row["bound"]
    require(proof["exact"] and proof["lower"] == proof["upper"] > 0, "unresolved offline cut")
    return proof["lower"]


def reference():
    ordinary = pinned(cohort.PREFIXES, cohort.PREFIXES_HASH)["policies"]
    units = read("wdbench.jsonl")
    mixed = read("mixed/wdbench.jsonl")
    result = {s: {} for s in MODELS}
    require(len(mixed) == len(units)*len(PRICES), "incomplete price anchors")
    for i, row in enumerate(units):
        model, q = row["model"], row["id"]
        prefix = ordinary[model]["by_query"][q]
        require(q not in result[model] and prefix["events"] == row["memo"]["events"]
                and prefix["opt"] == row["prefix_opt"], "inconsistent prefix cut")
        predictions = {"memo": row["memo"], "union": row["union"]}
        opt = {"events": prefix["opt"]}
        for p, anchor in zip(PRICES, mixed[i::len(units)], strict=True):
            require((anchor["alpha"], anchor["beta"]) == (p, 1)
                    and all(row[k] == anchor[k] for k in (*SHAPE, "id", "model", "prefix_opt", "positive",
                                                         "trace_sha256", "demand_sha256"))
                    and all(row["memo"][k] == anchor["memo"][k] for k in COUNTERS), "changed oracle inputs")
            opt[str(p)] = optimum(anchor)
            predictions[f"weighted{p}"] = anchor["union"]
        opt["items"] = optimum(row)
        require(tuple(opt) == LABELS, "unregistered offline prices")
        result[model][q] = dict(shape={k: row[k] for k in SHAPE}, opt=opt, predictions=predictions)
    for m in MODELS:
        require(result[m].keys() == ordinary[m]["by_query"].keys(), "incomplete offline scope")
    return result


def match(job, arm, q, ref, prediction):
    """Return both sides of a mismatch. No ordinary-event comparison is made for seals."""
    pricing = job["pricing"]
    if q not in pricing["totals"][arm]["selected"]:
        return None, pricing["excluded"][arm][q]
    actual, = [b for b in job["arms"][arm]["normalized"][q]["batches"] if b["eligible"]]
    checks = ref["shape"].copy()
    if prediction:
        keys = (*COUNTERS, "dual", "funded") if arm.startswith("weighted") else COUNTERS
        checks.update({k: prediction[k] for k in keys})
    drift = {k: [v, actual[k]] for k, v in checks.items() if v != actual[k]}
    return (None, drift) if drift else (actual, None)


def price_points(e, u):
    return {"events": e, **{str(p): e+p*u for p in PRICES}, "items": u}


def compare(observed, offline):
    """Report exact anchored ratios and recompute fixed choices over bounded and unbounded prices."""
    if not observed:
        return dict(unavailable="no common matching queries")
    arms = list(next(iter(observed.values())))
    total = {k: sum(row[k] for row in offline.values()) for k in LABELS}
    ratios = {}
    for a in arms:
        counts = {k: sum(row[a][k] for row in observed.values()) for k in LABELS}
        scores = {q: {k: Fraction(row[a][k], offline[q][k]) for k in LABELS} for q, row in observed.items()}
        require(all(v >= 1 for row in scores.values() for v in row.values()), "below offline price anchor")
        ratios[a] = dict(counts=counts, aggregate={k: Fraction(counts[k], total[k]) for k in LABELS}, by_id=scores)
    ranges = {}
    for label, pair in (("unit_to_sixteen", ("1", "16")), ("all", ("events", "items"))):
        bounds = {q: [v[k] for k in pair] for q, v in offline.items()}
        panel = {q: {a: [row[a][k] for k in pair] for a in arms} for q, row in observed.items()}
        game = Panel(bounds, panel, label == "all")
        ranges[label] = dict(fitted=game.study(), held_out=game.holdout())
    return dict(queries=list(offline), oracle=offline, total=total, ratios=ratios, ranges=ranges)


def evaluate(job, model, refs):
    """Match five direct schedules per model. Evaluate the seal's posting bill separately."""
    observed, offline, excluded, seals = {}, {}, {}, {}
    names = list(job["arms"]["main"]["normalized"])
    require(set(names) == refs.keys(), "different offline query cohort")
    for q in names:
        ref = refs[q]
        counts = {}
        for name, prediction in ref["predictions"].items():
            arm = name + "-" + model
            actual, reason = match(job, arm, q, ref, prediction)
            if actual is None:
                excluded.setdefault(q, {})[arm] = reason
                continue
            e, u = actual["events"], actual["items"]
            if "alpha" in actual:
                p, y = actual["alpha"], actual["dual"]
                require(e + p*u <= 2*y <= 2*ref["opt"][str(p)], "invalid fixed-price dual")
            counts[arm] = price_points(e, u)
        if q not in excluded:
            observed[q] = counts
            offline[q] = ref["opt"]
        seal = "seal-" + model
        actual, reason = match(job, seal, q, ref, None)
        if actual is None:
            seals[q] = dict(excluded=reason)
        else:
            u, minimum = actual["items"], ref["opt"]["items"]
            require(u >= minimum, "seal below posting optimum")
            seals[q] = dict(items=u, opt=minimum, ratio=Fraction(u, minimum), sealed=actual["sealed"])
    return dict(excluded=excluded, seals=seals, **compare(observed, offline))


def report(folder):
    result = review.report(folder)
    require(not result["issues"], "unresolved v3 discrepancy")
    anchors = reference()
    tags = [f"costs-crj467-price1-{m}" for m in ("ids", "http")]
    require(all(t in result["campaigns"] for t in tags), "missing either cost protocol")
    reports, panels = {}, {}
    for tag in tags:
        jobs = {m: evaluate(result["campaigns"][tag], m, anchors[m]) for m in MODELS}
        content = exact(jobs)
        panels[tag] = digest(encoded(content))
        reports[panels[tag]] = content
    return dict(format="crj-v3-offline-v1", plan_sha256=result["plan_sha256"],
                packs_sha256={k: result["packs_sha256"][k] for k in tags}, cuts_sha256=HASHES,
                prefixes_sha256=cohort.PREFIXES_HASH, panels=panels, reports=reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = encoded(report(args.folder))
    if args.verify:
        require(args.verify.read_bytes() == raw, "offline comparison drift")
    else:
        sys.stdout.buffer.write(raw)
