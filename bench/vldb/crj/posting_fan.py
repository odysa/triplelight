#!/usr/bin/env python3
"""Reconcile staged input, factorized demand and the mask directory on WDBench c2rpqs/143."""
import argparse
from fractions import Fraction
import json
import os

import corpus_deferred as trial
import posting_crossover_evidence as source
import posting_relay as relay
from corpus_deferred import ORDER, RESULTS, digest, encoded, fields, require, same, uint
from posting_envelope import interval
from posting_receipts import checked_runs, cli, read


KEY = "c2rpqs/143"
REVISION = "0aa977a4c623321f0528ec22d7ed580ec7415b09"
WORKERS = {**relay.WORKERS, "fan1": "efe9f60ac0380de8fc38b54445213c058c277f663400afca1744be873d362f7d"}
PRIOR_SHA = "c02bd4ff240fc8788c8dabbeb65b2c26ee72cf7bdda8ecf47d6cc77acf7dfa65"
ARMS = ("meeting", "relay-meeting")
FACTORS = ("1", "fan-single", "fan-exact", "fan-restrict")
GROUPS = {"relay1": {a: (a, "1") for a in relay.MEETING},
          "fan1": {f"{a}-{f}": (a, f) for a in ARMS for f in FACTORS}}
MASKS = ("mask_bytes", "mask_fills", "mask_hits", "mask_restricted", "mask_skipped")
WIDTH, SLOTS = 8, 4096
SETTINGS = dict(relay.SETTINGS, protocol="crj-fan-v1", query_id=KEY, prior_sha256=PRIOR_SHA,
                max_width=WIDTH, max_slots=SLOTS)


def collect(worker, store, case, arm, factor, attempts, dispatch):
    dispatch.touch(exist_ok=False)
    config = argparse.Namespace(**trial.LIMITS, store=store, crj=arm, factor=factor, dispatch_path=dispatch)
    with attempts.open("x") as out, trial.session("ids", worker, config) as proc:
        row, body = proc.ask(case.query)
        if body is not None:
            row.update(trial.check_body(body, case.variables, config.max_rows, row.get("id_rows")))
        row.update(id=case.key, batches=[trial.parse(line) for line in dispatch.read_bytes().splitlines()])
        print(json.dumps(row), file=out)


def counters(arm, factor):
    return relay.metrics(arm) + (() if factor == "1" else MASKS)


def capture(args):
    cases = {c.key: c for c in trial.prefix.cohort(args.source, args.store, "original")}
    fresh = args.command == "capture"
    if fresh:
        args.private.mkdir(mode=0o700)
        os.environ["RAYON_NUM_THREADS"] = str(SETTINGS["rayon_num_threads"])
    receipt = dict(settings=SETTINGS, original=not fresh, binary_sha256={}, runs={})
    for label, slots in GROUPS.items():
        worker = args.workers / f"ids-{label}"
        before = digest(worker.read_bytes())
        receipt["binary_sha256"][label] = before
        data = receipt["runs"][label] = {}
        for name, (arm, factor) in slots.items():
            tag = f"fanbasics-{name}" if label == "relay1" else f"fan1-{name}"
            attempts, log = (args.private / f"{stem}-{tag}.jsonl" for stem in ("probe", "debug"))
            if fresh:
                collect(worker, args.store, cases[KEY], arm, factor, attempts, log)
            data[name] = source.redact(arm, attempts.read_bytes(), log.read_bytes(), order=(KEY,),
                                       counters=counters(arm, factor))
    after = {k: digest((args.workers / f"ids-{k}").read_bytes()) for k in WORKERS}
    require(after == receipt["binary_sha256"], "binary changed")
    require(digest((args.store / "MANIFEST").read_bytes()) == SETTINGS["manifest_sha256"], "store changed")
    return receipt


def observed_mask(row, factor):
    """Bound count of nonsingleton hits without assuming the missing width histogram."""
    n = row["rows"]
    if factor == "1":
        return dict(calls=n, skipped=0, lookup=0, fill=0, projected=0, mask_bytes=0)
    require(all(uint(row[k]) for k in MASKS), "invalid mask counter")
    size, fill, hits, projected, skipped = (row[k] for k in MASKS)
    lookup = fill + hits
    require(size == SLOTS * 8 * (WIDTH + 1) and 0 < fill <= lookup <= n, "mask directory size or fills")
    require(projected <= hits and (factor == "fan-restrict" or projected == 0), "projection policy")
    require(hits <= skipped <= min(hits * WIDTH**2, n - max(fill, row["pairs"]))
            and (factor != "fan-single" or skipped == hits), "skipped demand")
    # Each width-k hit contributes k²−1 excess calls beyond the first. A restricted
    # hit uses a proper subset, so its maximum width is one less than WIDTH.
    excess = skipped - hits
    upper = min(hits, excess // 3)
    lower = (excess + WIDTH**2 - 2) // (WIDTH**2 - 1)
    require(lower <= upper and skipped <= (hits - projected) * WIDTH**2 + projected * (WIDTH - 1)**2,
            "impossible hit widths")
    return dict(calls=n - skipped, skipped=skipped, lookup=lookup, fill=fill, projected=projected,
                mask_bytes=size, max_nonsingleton_hits=upper, min_singleton_projections=max(0, projected - upper))


def reconcile(row, arm, factor, reference, original):
    fields(row, (*counters(arm, factor), "id", "policy", "typed"))
    repeated = {k: v for k, v in reference.items() if k not in relay.STAGING + ("peak_bytes",)}
    require(same({k: row[k] for k in repeated}, repeated) and uint(row["peak_bytes"], 1),
            "typed bag or traversal changed")
    replay = 8 * ((row["rows"] + 63) // 64)
    residual = reference["scratch_bytes"] - row["peak_bytes"] - replay
    if original:
        require(reference["input_bytes"] == 48 * row["rows"] and residual == 0, "staged peak identity")
    return dict(staged_total=reference["peak_bytes"], staged_input=reference["input_bytes"],
                staged_scratch=reference["scratch_bytes"], replay=replay, factor_crj=row["peak_bytes"],
                unexplained=residual)


def priced(traces):
    models = {}
    for name, coeff in (("common", ("lookup", "fill", "projected")), ("fill_only", ("fill",))):
        work = {f: [t["calls"], sum(t[k] for k in coeff)] for f, t in traces.items()}
        models[name] = dict(work=work, best={f: interval(f, {KEY: work}) for f in traces})
    exact, restrict = (traces[f] for f in ("fan-exact", "fan-restrict"))
    diff = {k: restrict[k] - exact[k] for k in ("calls", "lookup", "fill", "projected")}
    require(diff["lookup"] == 0, "unequal width-eight group counts")
    return dict(models=models, restrict_minus_exact=diff,
                exact_dominates=diff["calls"] > 0 and min(diff.values()) >= 0,
                extra_calls_per_lookup=Fraction(diff["calls"], exact["lookup"]).as_integer_ratio())


def report(receipt):
    runs = checked_runs(receipt, SETTINGS, GROUPS, WORKERS)
    prior = relay.check(read(RESULTS / "crj-posting-relay/ledger.json.gz", PRIOR_SHA))
    memory, demand = {}, {arm: {} for arm in ARMS}
    sizes = {}
    for label, slots in GROUPS.items():
        for name, (arm, factor) in slots.items():
            reference = prior[arm]["rows"][ORDER.index(KEY)]
            row, = runs[label][name]["rows"]
            memory[f"{label}/{name}"] = reconcile(row, arm, factor, reference, receipt["original"])
            if label == "fan1":
                trace = demand[arm][factor] = observed_mask(row, factor)
                if factor != "1":
                    width = 1 if factor == "fan-single" else WIDTH
                    require(sizes.setdefault(width, trace["lookup"]) == trace["lookup"], "group count drift")
    require(sizes[1] <= sizes[WIDTH], "singleton group count")
    return dict(format=SETTINGS["protocol"], receipt_sha256=digest(encoded(receipt)),
                revisions={"relay1": relay.REVISION, "fan1": REVISION} if receipt["original"] else None,
                memory=memory, demand=demand, prices={a: priced(demand[a]) for a in ARMS})


if __name__ == "__main__":
    cli(__doc__, capture, report)
