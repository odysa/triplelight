"""Reconcile overlapping proofs of exact lengths without changing prior executions."""

import argparse
from pathlib import Path

from ..cardinality import volume_acquire
from ..cardinality.capture import canonical
from ..injection import factor_products, projection_comparison as projections
from . import output_extension as output, path_union
from audit_pack import parse, require, same
from factor_diagnostic import encoded, write
from prepare import digest

PARENT = "126460cb62a13689801038a281385e0e8d749cfa88f2d8aa2bb480c480551846"
CONTROL = "c88d9dd44adc66f2bd64193389939bc5714c17077bfbc42e1b885b5acd60fa14"
EQUATIONS = "8356562c6b88a5cadde82c91cfb3af6d24e59c00eabf9e767915fbd9ba03a658"


def check(domain, additional, measured):
    require(len(domain) == len(set(domain)) and additional.keys() <= set(domain), "ineligible formula")
    require(set(measured).isdisjoint(additional), "already counted in a prior stage")
    require(all(type(n) is int and n > 100000 for n in additional.values()), "invalid formula size")


def products(checkout, earlier):
    """Rebuild the short proofs from measured lengths, including the two overlapping identities."""
    raw = (projections.EVIDENCE / "equations.json").read_bytes()
    require(digest(raw) == EQUATIONS, "changed product comparison")
    report = parse(raw)
    sizes, proofs = factor_products.checks(checkout)
    require(same(proofs, report["products"]) and report["original_agreement"] and not report["conflicts"],
            "different product proofs")
    extra = factor_products.separate(sizes, earlier)
    require(len(sizes) == 5 and len(extra) == 3 and report["earlier_threshold_overlap"] == 1,
            "changed product cohort")
    pin = digest(canonical(extra))
    require(pin == report["extra"]["sizes_sha256"], "changed extra product lengths")
    return extra, dict(products=EQUATIONS, assignment=pin, measured=False, post_hoc=True)


def promote(checkout):
    sources, lower, _ = path_union.promote(checkout)
    parent = digest(encoded(output.summarize(sources, lower, output.layout(checkout))))
    require(parent == PARENT, "changed numeric coverage ledger")
    report, additional = projections.compare(checkout)
    raw = (projections.EVIDENCE / "checked.json").read_bytes()
    require(digest(raw) == CONTROL and same(parse(raw), report), "changed formula comparison")
    require(report["intervals_consistent"] and report["original_agreement"], "inconsistent path intervals")
    require(report["additional_threshold_overlaps"] == 3 and len(additional) == 5, "changed symbolic cohort")
    domain = volume_acquire.registration()["secondary"]
    measured = sources.batches["path_secondary"]
    known, _ = output.known(sources)
    check(domain, additional, {key for key in sources.keys if known[key].exact is not None})
    unfinished = [key for key in domain if key not in measured]
    require(len(unfinished) == 66, "different number of unavailable secondary lengths")
    receipt = dict(projection=CONTROL, assignment=report["additions_sha256"], measured=False)
    extended = output.append(sources, lower, "path_formula", unfinished, additional, PARENT, receipt)
    first = output.summarize(extended, lower, output.layout(checkout))
    supplement, trail = products(checkout, additional)
    known, _ = output.known(extended)
    remaining = [k for k in extended.keys if known[k].exact is None]
    require(len(remaining) == 273, "changed number of uncovered exact lengths")
    check(remaining, supplement, additional)
    final = output.append(extended, lower, "factor_identities", remaining, supplement, digest(encoded(first)), trail)
    return final, lower, first


def summarize(checkout):
    sources, lower, first = promote(checkout)
    return dict(projected=dict(summary=digest(encoded(first)), corpus=first["corpus"],
                               delivery=first["delivery"]["all"]),
                cumulative=output.summarize(sources, lower, output.layout(checkout)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout))
