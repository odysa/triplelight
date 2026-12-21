"""Predict unobserved scalar probe ledgers from seven controls per query."""

from collections import Counter
from dataclasses import asdict, dataclass

from factor_compressed_cases import POLICIES, WITH_DEFER
from factor_compressed_receipts import confirmed
from factor_compressed_trials import MODES, TIERS
from factor_diagnostic import encoded
from factor_scope import digest, require


CONSUMERS = ("direct", "follow", "defer")
BASELINE = "joined/scalar"
BASIS = tuple(m for m in WITH_DEFER if m.startswith("joined/") or m.endswith("/scalar"))
TESTS = tuple(m for m in WITH_DEFER if m not in BASIS)
METRICS = ("seeks", "counts")


@dataclass(frozen=True)
class Forecast:
    state: str
    count: int | None = None
    selection: str | None = None
    seeks: int | None = None
    counts: int | None = None


def estimate(origin, column, row):
    """Read only the three controls at the corners of a rectangle."""
    controls = (origin, column, row)
    if not all(confirmed(r) for r in controls):
        return Forecast("basis_incomplete")
    if len({r["number"] for r in controls}) != 1:
        return Forecast("basis_disagrees")
    values = tuple(row["logical"][k] + column["logical"][k] - origin["logical"][k] for k in METRICS)
    if min(values) < 0:
        return Forecast("negative_prediction")
    return Forecast("predicted", row["number"], row["selection"], *values)


def forecast(inputs, mode):
    """All four producers use joined. All other consumers use scalar."""
    require(mode in TESTS and inputs.keys() == set(BASIS))
    consumer, source = mode.split("/")
    return estimate(inputs[BASELINE], inputs[f"{consumer}/scalar"], inputs[f"joined/{source}"])


def score(predicted, actual):
    if predicted.state != "predicted":
        return predicted.state
    if not confirmed(actual):
        return "target_incomplete"
    if predicted.count != actual["number"]:
        return "target_disagrees"
    if predicted.selection != actual["selection"]:
        return "producer_changed"
    if all(actual["logical"][k] == getattr(predicted, k) for k in METRICS):
        return "exact"
    if sum(actual["logical"][k] for k in METRICS) == predicted.seeks + predicted.counts:
        return "total_only"
    return "different"


def seal(jobs, controls):
    candidates, signature = {}, []
    require(len(controls) == len(jobs) * len(BASIS))
    for job in jobs:
        inputs = {m: controls[job, m] for m in BASIS}
        for mode in TESTS:
            value = forecast(inputs, mode)
            candidates[job, mode] = value
            signature.append((digest(job.query), mode, asdict(value)))
    return candidates, digest(encoded(signature))


def partition(jobs, modes, predictions, targets):
    outcomes, totals, error = Counter(), Counter(), Counter()
    largest = {name: 0 for name in (*METRICS, "probes")}
    for job in jobs:
        for mode in modes:
            estimate = predictions[job, mode]
            observed = targets[job, mode]
            result = score(estimate, observed)
            outcomes[result] += 1
            if result not in ("exact", "total_only", "different"):
                continue
            a = {k: getattr(estimate, k) for k in METRICS}
            b = {k: observed["logical"][k] for k in METRICS}
            a["probes"], b["probes"] = sum(a.values()), sum(b.values())
            for k in a:
                totals[f"predicted_{k}"] += a[k]
                totals[f"actual_{k}"] += b[k]
                gap = abs(a[k] - b[k])
                error[k] += gap
                largest[k] = max(largest[k], gap)
    n = len(jobs) * len(modes)
    require(sum(outcomes.values()) == n)
    return dict(assigned=n, outcomes=outcomes, matched_sums=totals, absolute_error=error, maximum_error=largest)


def report(jobs, predictions, targets):
    require(len(predictions) == len(targets) == len(jobs) * len(TESTS))
    historical = tuple(m for m in TESTS if m in MODES)
    added = tuple(m for m in TESTS if m not in MODES)
    require(set(historical) == {f"follow/{s}" for s in POLICIES if s != "scalar"})
    by_tier = {t: partition([j for j in jobs if j.tier == t], TESTS, predictions, targets) for t in TIERS}
    by_mode = {m: partition(jobs, [m], predictions, targets) for m in TESTS}
    return dict(all=partition(jobs, TESTS, predictions, targets),
                repeated_settings=partition(jobs, historical, predictions, targets),
                new_settings=partition(jobs, added, predictions, targets), tiers=by_tier, targets=by_mode)
