"""Validate the comparisons without using cache hints to upgrade any answer status."""
from collections import Counter

from .wire import RECORD
from ...cardinality import report, volume_comparison, volume_io, volume_plan
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest

CACHE = ("lookups", "hits", "writes")


def controls(model, rows, *, live=False):
    data, base = volume_plan.prior()
    typed, _, _, _ = report.anchors()
    historical = {r["key"]: r["rows"] for r in model.historical if r["status"] == "count"}
    observed, repeated, matched = {}, 0, 0
    for row in rows:
        if row["status"] != "count":
            continue
        key, value = row["key"], row["rows"]
        if key in observed:
            repeated += 1
            require(observed[key][1] == value, "changed repeat answer")
        observed[key] = ("cache_test", value)
        if key in historical:
            matched += 1
            require(value == historical[key], "changed historical answer")
    if live:
        require(matched == len(observed) and len({r["key"] for r in rows}) == len(rows),
                "live answers without historical validation")
        check = None
    else:
        check = volume_comparison.gate(model.registration["controls"], base, typed, observed)
        require(not check["failures"] and check["passed"] == 24, "typed control failed")
    ledger = report.score(data, observed)
    require(not report.errors(ledger), "inconsistent earlier observations")
    return dict(distinct=len(observed), attempts_agreeing_with_prior=matched, repeats=repeated,
                historical_overlap=len(observed.keys() & historical.keys()), typed_controls=check,
                comparison_sha256=digest(canonical(ledger)))


def evaluate(before, after, hints, claims):
    """Every intervention must preserve the semantic image and all cache operations."""
    observations, totals = [], Counter()
    for i, (base, changed, facts) in enumerate(zip(before, after, hints, strict=True)):
        status = RECORD.get(changed["status"], changed["status"])
        require(base["status"] == status and base["rows"] == changed["rows"], "answer divergence")
        require(all(changed[k] == base[k] for k in ("phase", "key", "state")), "state divergence")
        a, b = base["metrics"], changed["metrics"]
        if not facts:
            require(changed["checks"] == base["checks"] and a == b, "ordinary path diverged")
            continue
        require(status == "count" and base["rows"] > 0, "nonpositive substitution")
        require(all(a[k] == b[k] for k in CACHE), "changed cache activity")
        require(all(a[k] >= b[k] for k in volume_io.METRICS) and base["checks"] >= changed["checks"],
                "extra work")
        removed = sum(a[k] - b[k] for k in ("searches", "visits"))
        claim = claims[str(i)]
        require(claim["lower"] <= removed <= claim["upper"], "wrong removal bound")
        totals.update(queries=1, lower=claim["lower"], upper=claim["upper"], observed=removed,
                      positive=int(removed > 0), exact=int(claim["lower"] == claim["upper"]))
        observations.append(dict(attempt=i, lower=claim["lower"], upper=claim["upper"],
                                 removed=removed, kind=claim["kind"]))
    require(len(observations) == len(claims), "missing intervention")
    return dict(totals=totals, comparisons=observations)


def quantiles(values):
    nanos = sorted(values)
    if not nanos:
        return {}
    return {f"p{q}": nanos[(len(nanos)*q-1)//100] for q in (50, 95, 99)}


def charges(rows):
    totals, successful = Counter(), Counter()
    for row in rows:
        for book in [totals, successful] if row["status"] == "count" else [totals]:
            book.update(attempts=1, work_ns=row["work_ns"], inspect_ns=row["inspect_ns"],
                        checks=row["checks"], debit=1 + row["metrics"]["visits"] + row["metrics"]["searches"])
            for key, n in row["metrics"].items():
                book[key] = max(book[key], n) if key == "peak_live" else book[key] + n
    return dict(all=totals, completed=successful, statuses=Counter(r["status"] for r in rows),
                work_ns=quantiles(r["work_ns"] for r in rows),
                completed_ns=quantiles(r["work_ns"] for r in rows if r["status"] == "count"))


def shifts(reference, new):
    changes = Counter()
    for a, b in zip(reference, new, strict=True):
        require((a["key"], a["phase"]) == (b["key"], b["phase"]), "comparison changed")
        if a["status"] == b["status"] == "count":
            require(a["rows"] == b["rows"], "changed answer on repeated attempt")
        changes[f'{a["status"]} -> {b["status"]}'] += 1
    return changes


def profile(rows):
    grouped = {}
    for phase in dict.fromkeys(r["phase"] for r in rows):
        grouped[phase] = charges([r for r in rows if r["phase"] == phase])
    return dict(phases=grouped, **charges(rows))


def clock(rows, mode, limits):
    phase_caps = dict(zip(("primary", "repeat", "secondary"), limits["phase_seconds"], strict=True))
    phase_caps["live"] = limits["live_total_seconds"]
    elapsed = 0
    for row in rows:
        phase = row["phase"]
        query = limits["repeat_seconds"] if phase == "repeat" else limits["query_seconds"]
        if mode == "REPLAY":
            require(elapsed < limits["replay_total_watchdog"] * 10**9
                    and row["status"] not in {"window", "timeout"}, "replay hit real watchdog")
        else:
            allowed = min(query * 10**9, phase_caps[phase] * 10**9 - elapsed)
            require((row["status"] == "window") == (allowed <= 0), "window accounting")
            require(row["status"] != "timeout" or row["work_ns"] >= allowed, "early timeout")
        elapsed += row["work_ns"]
