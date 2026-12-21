"""Predict the cold fence effect using only earlier root decisions and mandatory probe counts."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from factor_compressed import telemetry
from factor_compressed_admission import measured
from factor_compressed_receipts import confirmed, read
from factor_compressed_trials import TIERS, order, requests
from factor_defer_verified import PRIOR
from factor_diagnostic import encoded, write
from factor_filter_projection import cold
from factor_hdt_verified import worker_data
from factor_race_report import probes
from factor_scope import digest, require


def shape(ends):
    if ends is None:
        return "inactive"
    n, m = ends
    if n < 32 or m < 512:
        return "small"
    return "eligible" if n < 512 or m > 16 * n else "balanced"


@dataclass(frozen=True)
class Prediction:
    geometry: str
    local: str
    pooled: str
    probes: int
    savings: int


def predict(width, ends, scalar, full):
    require(confirmed(full) and confirmed(scalar) and full["number"] == scalar["number"])
    category = shape(ends)
    local = "posting" if full["selection"] == "accepted" else full["selection"]
    total = probes(full["logical"])
    if category == "eligible":
        require(local == "declined" and width in (2, 3))
        savings = scalar["logical"]["base_probes"] - width
        require(0 <= savings <= total and total == probes(scalar["logical"]))
        return Prediction(category, local, "fence" if width == 2 else "window", total, savings)
    return Prediction(category, local, local, total, 0)


def model(jobs, prior, earlier):
    predictions = {}
    for i, (_, mode, job) in enumerate(order(jobs)):
        if mode != "joined/packed":
            continue
        directory = prior / f"{i:03}"
        events, _ = telemetry((directory / "trace").read_bytes(), b"")
        require(cold(events))
        _, ends, _, _ = measured(directory)
        predictions[job] = predict(job.width, ends, earlier[job.query, "joined/scalar"], earlier[job.query, mode])
    require(set(predictions) == set(jobs))
    return predictions


def totals(rows):
    return dict(n=len(rows), shapes=Counter(row.geometry for row in rows),
                local=Counter(row.local for row in rows), pooled=Counter(row.pooled for row in rows),
                local_probes=sum(row.probes for row in rows), savings=sum(row.savings for row in rows),
                pooled_probes=sum(row.probes - row.savings for row in rows))


def certificate(jobs, predictions):
    plan = [(digest(job.query), asdict(predictions[job])) for job in jobs]
    by_tier = {tier: totals([predictions[j] for j in jobs if j.tier == tier]) for tier in TIERS}
    return dict(prior=PRIOR, plan=digest(encoded(plan)), all=totals(list(predictions.values())), groups=by_tier)


def score_prediction(expectation, mode, route, row):
    if route == "incomplete":
        return "incomplete"
    if row.get("physical", {}).get("cold_capacity_changed", 0):
        return "different_capacity"
    split = mode == "fence64_split"
    require(split or mode in ("fence64", "full64"))
    if route != (expectation.pooled if split else expectation.local):
        return "different_route"
    actual = probes(row["logical"])
    price = expectation.probes - (expectation.savings if split else 0)
    return "match" if actual == price else "different_work"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "prior", "comparison", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    jobs = list(requests(args.queries, args.receipts))
    archive, signature = worker_data(args.queries, args.receipts, args.prior)
    require(digest(args.comparison.read_bytes()) == PRIOR and signature == read(args.comparison)["receipts"])
    write(args.output, certificate(jobs, model(jobs, args.prior, archive)))
