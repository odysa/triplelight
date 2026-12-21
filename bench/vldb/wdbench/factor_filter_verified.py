"""Check full, hybrid and streaming OPTIONAL access at fixed and enlarged caches."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from audit_pack import STORE, sha
from factor_compressed_receipts import confirmed, cross_source, read
from factor_compressed_trials import TIERS, order, requests
from factor_compressed_verified import contract, pairs, panel
from factor_defer_verified import HDT_PLAN, PRIOR, repeat, score
from factor_diagnostic import encoded, write
from factor_filter_forecast import certificate, model, score_prediction
from factor_filter_projection import receipt
from factor_filter_trials import PRIMARY, SPLIT, capture, registration
from factor_follow_verified import versus
from factor_hdt_capture import choose
from factor_hdt_verified import replies, worker_data
from factor_scope import digest, mirror, require
from run import TRIPLES

REVISION = "de2e669a73a813d9850237d33f84e4fdd2108fd9"
FORECAST = "71bee8bcab0cebe1c3feeb7fab97dd8b5eeb22a0d8a25b56b9ad8c80a9b9b5a7"


def collect_controls(folder, jobs, split):
    frozen = registration(jobs, split, REVISION)
    require(frozen == read(folder / "schedule.json"))
    meta = read(folder / "complete.json")
    stopped = meta.get("stopped_before_open")
    if stopped:
        require(stopped in ("space", "window") and meta["source"] is None)
    else:
        require(meta["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(meta["worker"]["revision"] == REVISION and sha(meta["worker"]["sha256"]))
    lookup, rows = {}, []
    for i, (_, mode, job) in enumerate(order(jobs, tuple(frozen["controls"]))):
        packet = read(folder / f"{i:03}.json")
        row = receipt(folder / f"{i:03}", packet, mode, job)
        require((job, mode) not in lookup and (not stopped or row == {"status": stopped}))
        lookup[job, mode] = row
        rows.append(row)
    require(len(lookup) == frozen["attempts"])
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    proof = dict(frozen=frozen, worker=meta["worker"], archive=digest(encoded(files)),
                 receipts=digest(encoded(rows)))
    if stopped:
        proof.update(stopped_before_open=stopped)
    return lookup, proof


def route(row):
    if not confirmed(row):
        return "incomplete"
    if row["selection"] != "accepted":
        return row["selection"]
    method, = [k.removeprefix("via_") for k, n in row["physical"].items() if k.startswith("via_") and n]
    return method


def transitions(jobs, lookup, left, right):
    result = pairs(jobs, lookup, left, right)
    active, traffic = Counter(), Counter()
    for job in jobs:
        before, after = lookup[job, left], lookup[job, right]
        active[route(before) + " to " + route(after)] += 1
        if not (confirmed(before) and confirmed(after)) or before["number"] != after["number"]:
            traffic["incomplete"] += 1
            continue
        for key in ("payload_bytes", "visits", "decoded_rows", "mask_rows", "frame_rows"):
            a, b = before["physical"].get(key, 0), after["physical"].get(key, 0)
            traffic[f"{key}_{versus(b, a)}"] += 1
            traffic[f"{key}_control"] += a
            traffic[f"{key}_candidate"] += b
    return dict(**result, readers=active, projected=traffic)


def original(before, after):
    # The new reader ledger adds labels for routing and occupancy.
    # Only those labels were absent from the full-posting record.
    if confirmed(after):
        labels = {"via_posting", "empty", "emitted", "cold_capacity_changed"}
        observed = {k: v for k, v in after["physical"].items() if k not in labels}
        after = dict(after, physical=observed)
    return repeat(before, after)


def comparison(mode):
    if mode in SPLIT:
        same = mode.removesuffix("_split")
        return (same, same.replace("64", "256"))
    if mode == "full64":
        return ()
    if mode == "full256":
        return ("full64",)
    return ("full256", mode.replace("256", "64")) if mode.endswith("256") else ("full64",)


def group(jobs, lookup, source, references, split):
    modes = SPLIT if split else PRIMARY
    result = {}
    for mode in modes:
        rows = [lookup[job, mode] for job in jobs]
        scores = Counter(score(row, references[job.query]) for row, job in zip(rows, jobs, strict=True))
        state = Counter(source[job].geometry + " to " + route(row) for job, row in zip(jobs, rows, strict=True))
        compared = {name: transitions(jobs, lookup, name, mode) for name in comparison(mode)}
        scalar = pairs(jobs, lookup, "joined/scalar", mode, cross_source)
        result[mode] = dict(panel(rows), independent=scores, geometry=state, baseline=scalar, compared=compared)
        if mode == "full64":
            result[mode]["earlier"] = Counter(original(lookup[job, "joined/packed"], row)
                                              for job, row in zip(jobs, rows, strict=True))
        if mode in ("full64", "fence64", "fence64_split"):
            result[mode]["forecast"] = Counter(score_prediction(source[job], mode, route(row), row)
                                               for job, row in zip(jobs, rows, strict=True))
    agreement = Counter(contract({m: lookup[job, m] for m in modes}) for job in jobs)
    return dict(assigned=len(jobs), agreement=agreement, shapes=Counter(source[job].geometry for job in jobs), modes=result)


def reduce(folder, jobs, checkout, receipts, prior, comparison_path, hdt, primary=None):
    previous, ledger = worker_data(checkout, receipts, prior)
    require(digest(comparison_path.read_bytes()) == PRIOR and ledger == read(comparison_path)["receipts"])
    source = model(jobs, prior, previous)
    forecast = digest(encoded(certificate(jobs, source)))
    require(forecast == FORECAST)
    require(digest((hdt / "schedule.json").read_bytes()) == HDT_PLAN)
    answers, identity = replies(hdt, list(choose(checkout, receipts)))
    references = {mirror(query): answer for query, answer in answers.items()}
    require(set(references) == {j.query for j in jobs})
    split = primary is not None
    lookup, proof = collect_controls(folder, jobs, split)
    if split:
        before, reference = collect_controls(primary, jobs, False)
        require(reference["worker"] == proof["worker"])
        proof.update(primary=reference["receipts"])
        lookup.update(before)
    for job in jobs:
        for prior_mode in ("joined/scalar", "joined/packed"):
            lookup[job, prior_mode] = previous[job.query, prior_mode]
    by_tier = {tier: group([j for j in jobs if j.tier == tier], lookup, source, references, split) for tier in TIERS}
    return dict(**proof, prior=PRIOR, forecast=forecast, independent=identity, groups=by_tier,
                all=group(jobs, lookup, source, references, split))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture", "reduce"))
    for name in ("queries", "receipts", "output"):
        parser.add_argument(name, type=Path)
    for name in ("private", "worker", "store", "prior", "comparison", "hdt", "primary"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--split", action="store_true")
    parser.add_argument("--stop", help="End of read-only slot in UTC, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    jobs = list(requests(args.queries, args.receipts))
    frozen = registration(jobs, args.split, REVISION)
    if args.mode == "register":
        write(args.output, frozen)
    elif args.mode == "reduce":
        require(args.split == (args.primary is not None))
        result = reduce(args.private, jobs, args.queries, args.receipts, args.prior,
                        args.comparison, args.hdt, args.primary)
        write(args.output, result)
    else:
        require(args.output.read_bytes() == encoded(frozen))
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        capture(args.private, jobs, frozen, args.store, args.worker, stop)
