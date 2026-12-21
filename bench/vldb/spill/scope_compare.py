"""Pair same-shape projection orders, preserving both complete sessions."""
from fractions import Fraction
import json

from .scope_report import ORDERS, ROOT, records, render, report, require


def change(pairs, name):
    differences = [right[name]-left[name] for left, right in pairs]
    return dict(
        lower=sum(d < 0 for d in differences),
        higher=sum(d > 0 for d in differences),
        tied=differences.count(0),
    )


def compare(rows):
    groups = [rows[i:i+len(ORDERS)] for i in range(0, len(rows), len(ORDERS))]
    for group in groups:
        require(tuple(r["order"] for r in group) == ORDERS, "missing order")
        same = ("case", "mode", "kernel", "quota", "status", "rows", "written")
        require(all(len({r[k] for r in group}) == 1 for k in same), "unmatched cell")
    good = [group for group in groups if group[0]["status"] == "ok"]
    orders, deltas = {}, {}
    for i, order in enumerate(ORDERS):
        successes = [group[i] for group in good]
        failures = [group[i] for group in groups if group[0]["status"] != "ok"]
        info = dict(successful_rows=sum(r["materialized"] for r in successes),
                    failed_rows=sum(r["materialized"] for r in failures))
        if order != "off":
            ratios = [Fraction(r["held_bytes"], r["pair_bytes"]) for r in successes]
            info.update(held_above_half=sum(2*r > 1 for r in ratios),
                        max_held_over_pair=str(max(ratios)))
        orders[order] = info
        if i >= 2:
            pairs = [(group[i-1], group[i]) for group in good]
            fields = ("held_rows", "held_bytes", "input_rows", "input_bytes",
                      "peak_reserved", "materialized", "written")
            deltas[ORDERS[i-1]+"_to_"+order] = {k: change(pairs, k) for k in fields}
    return dict(matched_successes=len(good), orders=orders, paired=deltas)


def sessions():
    require((ROOT/"scope-plan.tsv").read_text() == render(), "changed registration")
    summaries = {}
    captures = []
    for name in ("scope", "scope-repeat"):
        raw = (ROOT/f"{name}.tsv").read_text()
        actual = report(raw)
        require(json.loads((ROOT/f"{name}-summary.json").read_text()) == actual, "changed receipt")
        rows = list(records(raw))
        captures.append(rows)
        summaries[name] = dict(sha256=actual["receipt_sha256"], **compare(rows))
    fields = captures[0][0].keys()
    differing = {key: sum(r[key] != s[key] for r, s in zip(*captures, strict=True)) for key in fields}
    return dict(sessions=summaries, repeated_differences={k:v for k,v in differing.items() if v})


if __name__ == "__main__":
    print(json.dumps(sessions(), indent=2, sort_keys=True))
