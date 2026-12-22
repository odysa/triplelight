"""Freeze independent COUNT checks without opening an executor response."""

import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import guarded_capture, guarded_scope, product_capture, product_score, terminal_products
from .output_limits import archived, subject_union
from factor_diagnostic import encoded, write
from factor_scope import MANIFEST, digest, require

CAP = 100000
SCHEDULES = {
    "terminal": "6381b482f2c4267e5e441d5538af812c4ea8723a70b5969e120f24e2e7efaf1d",
    "guarded": "592bb151885d3cc3d5b014d1ebc88ea90ede213c243fd1ada47a425ee0e6e09f",
}


@dataclass(frozen=True)
class Claim:
    key: str
    query: bytes
    tier: str
    lower: int
    exact: bool


def band(n):
    if n is None:
        return "unknown"
    require(type(n) is int and n >= 0)
    if n == 0:
        return "zero"
    if n <= CAP:
        return "positive_within_cap"
    if n < 1 << 63:
        return "large_i64"
    if n < 1 << 64:
        return "unsigned_only"
    if n < 1 << 128:
        return "wide"
    return "overflow"


def evidence(item, history, subject):
    prior, added = history.get(item.key), subject.get(item.key)
    sources = [n for n in (prior, added) if n is not None]
    require(type(item.lower) is int and item.lower >= 0 and type(item.exact) is bool)
    require(all(type(n) is int and n >= item.lower and (not item.exact or n == item.lower) for n in sources))
    require(len(set(sources)) <= 1)
    if not sources:
        return "neither", None
    return ("both" if len(sources) == 2 else "subject" if added is not None else "prior"), sources[0]


def delivery(value, threshold, lower):
    if value is not None:
        require(not threshold or value > CAP)
        return "exact_over" if value > CAP else "within_rows"
    if threshold:
        return "threshold_only"
    return "native_only" if lower > CAP else "open"


def panel(items, history, subject, thresholds):
    origins, widths, bounds, wide = Counter(), Counter(), Counter(), Counter()
    signed, transitions, limits = [], Counter(), Counter()
    for item in items:
        tag, value = evidence(item, history, subject)
        origins[tag] += 1
        widths[band(value)] += 1
        transitions[f"{band(item.lower)} to {band(value)}"] += 1
        if value is None:
            bounds["no_reference"] += 1
        else:
            bounds["exact" if item.exact else "tight" if item.lower == value else "strict"] += 1
            if value >= 1 << 64:
                wide[item.lower.bit_length(), value.bit_length()] += 1
        threshold = item.key in thresholds
        limits[delivery(value, threshold, item.lower)] += 1
        signed.append((digest(item.query), tag, value, threshold))
    require(len(items) == len({p.key for p in items}) == len({p.query for p in items}))
    return dict(assigned=len(items), origins=origins, bands=widths, bounds=bounds, delivery=limits,
                lower_over=sum(p.lower > CAP for p in items), transitions=transitions,
                wide_bits=[dict(lower=lo, exact=hi, cases=n) for (lo, hi), n in sorted(wide.items())],
                checks=digest(encoded(signed)))


def group(items, prior, subject, thresholds):
    return dict(overall=panel(items, prior, subject, thresholds),
                strata={name: panel([p for p in items if p.tier == name], prior, subject, thresholds)
                        for name in sorted({p.tier for p in items})})


def freeze(checkout):
    single = terminal_products.jobs(checkout)
    stars = list(guarded_scope.requests(checkout))
    entries = {
        "terminal": [Claim(p.key, p.query, p.tier, p.count, True) for p in single],
        "guarded": [Claim(p.key, p.query, p.tier, p.lower, p.exact) for p in stars],
    }
    require(len(single) == 227 and len(stars) == 106)
    require(len({p.key for rows in entries.values() for p in rows}) == len(single) + len(stars))
    require(len({p.query for rows in entries.values() for p in rows}) == len(single) + len(stars))
    require(digest(encoded(product_capture.register(single))) == SCHEDULES["terminal"])
    require(digest(encoded(guarded_capture.register(stars))) == SCHEDULES["guarded"])
    prior, original = product_score.reconcile(checkout, {})
    subject = subject_union.register()
    values, combined = product_score.reconcile(checkout, {"subject": subject})
    require(not original["conflicts"] and not combined["conflicts"])
    require(values == prior | subject)
    thresholds = archived.inputs(checkout).thresholds
    proof = {k: group(v, prior, subject, thresholds) for k, v in entries.items()}
    receipt = dict(source=MANIFEST, schedules=SCHEDULES, subject=subject_union.RECEIPT,
                   history=original["evidence"], reconciled=combined["evidence"], cap=CAP,
                   domain=681, assigned=len(single) + len(stars), panels=proof)
    return receipt, values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    frozen, _ = freeze(args.checkout)
    write(args.output, frozen)
