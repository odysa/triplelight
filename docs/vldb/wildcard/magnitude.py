"""Secondary check for concentration in the aggregate row floors."""

import argparse
from collections import Counter
from pathlib import Path

from . import model, review
from ..output_limits import costs
from audit_pack import require
from factor_diagnostic import write


def profile(values):
    values = sorted(values)
    require(len(values) % 2 == 1, "odd cohort required")
    model.counts(values)
    return dict(size=len(values), middle=values[len(values) // 2], total=sum(values),
                excluding_first=sum(values[:-1]), excluding_two=sum(values[:-2]),
                over_64=sum(v >= 1 << 64 for v in values), over_128=sum(v >= 1 << 128 for v in values))


def summarize(checkout, folder):
    receipt, estimates = review.load(checkout, folder)
    inputs = {case.key: shape for case, shape in model.cases(checkout) if shape}
    require(set(inputs) == set(estimates), "different post hoc cohort")
    groups = {}
    for key, r in estimates.items():
        shape = inputs[key]
        name = f"branches={len(shape.chains)} depth={1 + max(len(t) for _, t in shape.chains)}"
        total = groups.setdefault(name, Counter())
        total["assigned"] += 1
        total["above"] += r["lower"] > costs.ROWS
        total["collapse"] += r["lower"] == r["upper"]
        total["needs_more_than_u64"] += r["lower"] >= 1 << 64
        total["fits_u128"] += r["upper"] < 1 << 128
        for field in ("baseline", "lower", "upper"):
            col = "max_" + field + "_bits"
            total[col] = max(total[col], r[field].bit_length())
    return dict(receipt=receipt, shapes=groups, post_hoc=True,
                counts={f: profile(r[f] for r in estimates.values()) for f in ("baseline", "lower", "upper")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private))
