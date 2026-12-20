"""Audit the observed price curve and evaluate feasible controls at the same price."""
import argparse
from fractions import Fraction
import json
from math import isqrt
from pathlib import Path

from .dispatch import validate
from .exhaustive import check as exhaustive
from .model import Prices
from .report import RESULTS, compare_cases, lines, summarize, wd_cases

ALPHAS = (1, 4, 16)


def square(n, m):
    """(Distinct, deliveries) with m hub-side exhaustions in the square family."""
    k = isqrt(n)
    if n < 1 or k * k != n or not 0 <= m <= n:
        raise ValueError("invalid square tradeoff parameters")
    distinct = 2*m + (2*n+1 if m else 0) + (n-m)*(k+1) + (k if m < n else 0)
    return distinct, m*(2*n+3) + (n-m)*(2*k+1)


def price(row, alpha):
    return row["events"] + alpha * row["items"]


def curve(unit, rows):
    """OPT is a concave lower envelope. One feasible plan tests every price."""
    offerings = [unit["memo"], unit["union"], *(r["union"] for r in rows)]
    posting = unit["bound"]["lower"]
    last, previous, slope = unit["prefix_opt"], 0, None
    for alpha, row in zip(ALPHAS, rows, strict=True):
        if row["memo"]["events"] != unit["memo"]["events"] or row["memo"]["items"] != unit["memo"]["items"]:
            raise ValueError("memo control changed")
        current = row["bound"]["lower"]
        delta = Fraction(current - last, alpha - previous)
        if delta < posting or (slope is not None and delta > slope):
            raise ValueError("price curve violates concavity or asymptotic slope")
        if current > min(price(plan, alpha) for plan in offerings):
            raise ValueError("an observed plan is cheaper than the claimed optimum")
        last, previous, slope = current, alpha, delta


def report(folder):
    units = lines(folder / "wdbench.jsonl")
    compare_cases(units, list(wd_cases()))
    weighted = folder / "mixed"
    rows = lines(weighted / "wdbench.jsonl")
    expected = [dict(r, alpha=a, beta=1) for a in ALPHAS for r in wd_cases()]
    compare_cases(rows, expected)
    ledger = json.loads((weighted / "dispatch.json").read_bytes())
    validate(ledger, rows, weighted=True)
    for i, unit in enumerate(units):
        curve(unit, rows[i::len(units)])
    totals = dict(checked_runs=len(ledger["runs"]), prices={})
    for a in ALPHAS:
        selected = [r for r in rows if r["alpha"] == a]
        summary = summarize(selected)
        for model, data in summary.items():
            controls = [r for r in units if r["model"] == model]
            actual = [r for r in selected if r["model"] == model]
            data["union_only_control"] = sum(price(r["union"], a) for r in controls)
            data["funded"] = sum(r["union"]["funded"] for r in actual)
            data["dual"] = sum(r["union"]["dual"] for r in actual)
            data["sum_of_separate_minima"] = sum(r["prefix_opt"] + a * r["bound"]["lower"] for r in controls)
        totals["prices"][str(a)] = summary
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    if args.exhaustive:
        result = {str(a): exhaustive(Prices(alpha=a, beta=1)) for a in ALPHAS}
    else:
        result = report(args.results)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
