"""Predict upper bounds from public WD2 multiplicities, before running the eager policy."""
import json

from . import chunk_capture, chunk_dispatch
from .mask_model import eager_budget


def bounds(arms):
    direct, negative = arms["linked"], arms["negative"]
    d, n = direct["pairs"], direct["rows"]
    positive, rejected = direct["marked_labels"], negative["marked_labels"]
    w, c = d//32, (n+31)//32
    total = d+3*n
    costs = [a["marked_labels"]+3*a["marked_rows"] for a in (direct, negative)]
    base = d+2*c+min(costs)
    if positive+rejected != d or sum(costs) != total or base != direct["best"]:
        raise ValueError("fixed scans cannot both be correct")
    # An unweighted observed label contributes at least four score units.
    # At most every label of the opposite sign can precede those labels.
    guaranteed = min(positive+(total+7)//8, rejected+total//8+1)
    last = min(d, guaranteed//32*32+31)
    budget = eager_budget(d, n)
    if positive > budget and guaranteed > d:
        # Other cohorts may need an additional scan. Do not silently impute zero.
        raise ValueError("a second pass cannot be ruled out")
    upper = base+3*(last//32)+min(budget, positive)
    # Stronger conditional estimate given an earlier diagnostic. The
    # single-anchor pass probes the smaller unobserved sign. Either
    # unobserved count can equal that measured value.
    reads = arms["anchored"]["weights"]
    possible = [p for p in {reads, d-w-reads} if 0 <= p <= positive and 0 <= d-w-p <= rejected]
    if not possible:
        raise ValueError("incompatible number of terminal samples")
    conditional = base+3*(last//32)+min(budget, max(possible))
    return dict(labels=d, positive=positive, rows=n, prior_bitmap=arms["bitmap"]["total"],
                prior_certified=arms["certified"]["total"], eager_limit=budget,
                latest_prefix=last, additional_sign_word_reads=0, costs_only_upper=upper,
                previous_probe_upper=conditional)


def report():
    ledger = chunk_dispatch.linked.read_ledger(chunk_capture.DIRECTORY / "wdbench.jsonl")
    cases = {key: bounds(arms) for key, arms in chunk_dispatch.verify(ledger)["modeled"].items()}
    totals = {key: sum(row[key] for row in cases.values()) for key in (
        "prior_bitmap", "prior_certified", "costs_only_upper", "previous_probe_upper"
    )}
    return dict(source_revision=ledger["revision"], projected=True, cases=cases, totals=totals)


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
