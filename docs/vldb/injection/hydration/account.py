"""Conservative accounting of graph work. All cache operations and attempt intercepts stay paid."""
from collections import Counter
from hashlib import sha256
from math import prod

from .prefix import Prefix
from ..factor_span import require
from ..product_timeline import debit
from ...cardinality.capture import canonical


def lower(seed, n):
    """Minimum uncached graph work for a replaced seed with known positive bag size."""
    require(seed.flat and type(n) is int and 0 < n < 1 << 63, "untrusted hint")
    if len(seed.pattern.required) != 1:
        return 0
    atom, = seed.pattern.required
    if atom.kind == "edge":
        # Direct triples visit each match (and possibly more for a diagonal).
        return n + 1
    if seed.mode != "ANCHORED":
        return 0
    require(atom.kind in {"star", "plus", "maybe"} and atom.links, "unexpected closure")
    visits = n if atom.kind == "plus" else n - 1
    return visits + int(visits > 0)


def interval(seeds, hints, metrics):
    require(len(hints) == len(seeds) and hints, "seed layout")
    fixed, anchored = 0, []
    for seed, size in zip(seeds, hints, strict=True):
        if size is None:
            continue
        work = lower(seed, size)
        if seed.mode == "ANCHORED":
            anchored.append(work)
        else:
            fixed += work
    require(metrics["lookups"] >= len(anchored), "absent root lookup")
    # Every hit could have served an expensive anchor, including through an earlier failed attempt.
    forced = fixed + sum(sorted(anchored, reverse=True)[metrics["hits"]:])
    upper = metrics["searches"] + metrics["visits"]
    require(forced <= upper, "violated graph-work floor")
    if all(hints):
        require(metrics["lookups"] == len(anchored), "unexpected nested call")
        return upper, upper
    return forced, upper


def claim(seeds, hints, row):
    amount = row["rows"]
    require(amount > 0, "not positive")
    partial = prod(n for n in hints if n)
    require(partial and amount % partial == 0, "incompatible component")
    if all(hints):
        require(partial == amount, "changed total")
    bounds = interval(seeds, hints, row["metrics"])
    anchors = sum(s.mode == "ANCHORED" for s, n in zip(seeds, hints, strict=True) if n)
    return dict(queries=1, substituted=sum(n is not None for n in hints),
                anchored=anchors, lower=bounds[0], upper=bounds[1], original=debit(row))


def forecasts(forms, prior, registration, plans, attempts):
    book = Prefix(forms, prior, registration, plans)
    for row in attempts:
        key = row["key"]
        method, forecast, hints = book.propose(key)
        yield row, method, forecast, hints
        if row["status"] == "count":
            book.accept(key, row["rows"])


def run(forms, prior, registration, plans, attempts):
    totals, reasons = Counter(), Counter()
    scopes = {}
    trace = sha256()
    for row, method, forecast, hints in forecasts(forms, prior, registration, plans, attempts):
        key = row["key"]
        trace.update(canonical([key, method, forecast, hints]))
        totals.update(attempts=1, original=debit(row), hinted=any(hints))
        if row["status"] != "count":
            reasons.update(["failure"])
            totals.update(failures=1, failure_price=debit(row), failure_hints=any(hints))
            continue
        amount = row["rows"]
        require(forecast is None or forecast == amount, "full forecast disagreement")
        if forecast is not None:
            totals.update(earlier=1, earlier_debit=debit(row),
                          earlier_writes=row["metrics"]["writes"] > 0)
        if method == "control":
            reasons.update(["control"])
        elif not amount:
            reasons.update(["zero"])
        elif not hints:
            reasons.update(["outside"])
        elif not any(hints):
            reasons.update(["no_flat_size"])
        else:
            if all(hints):
                require(forecast is not None, "new whole forecast")
                label = "full"
            else:
                label = "earlier_partial" if forecast is not None else "new_partial"
            reasons.update([label])
            verified = claim(plans[key], hints, row)
            scopes.setdefault(label, Counter()).update(verified)
            totals.update(removed_lower=verified["lower"], removed_upper=verified["upper"])
    require(sum(reasons.values()) == len(attempts), "lost disposition")
    totals.update(remaining_lower=totals["original"] - totals["removed_upper"],
                  remaining_upper=totals["original"] - totals["removed_lower"])
    return dict(totals=totals, disposition=reasons, scopes=scopes, trace_sha256=trace.hexdigest())
