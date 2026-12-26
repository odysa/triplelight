"""Rebuild the three aggregate reports from a compact receipt and pinned public ledgers."""

import argparse
from fractions import Fraction
import json
from pathlib import Path

from ....wdbench.prepare import digest
from .. import prices, subset
from ..capture import LARGE, POLICIES, REFERENCE
from ..report import check, fingerprint as digest_field, natural
from .concordance import compare


RECEIPT = REFERENCE.parents[1] / "crj-visible-01/receipt.json"
PIN = "25007783cfc5c1d2e72d6c20f0db7fc9f45ce21ee6b7f98ddb667ca5639f0650"


def fingerprint(report):
    return digest(json.dumps(report, sort_keys=True, separators=(",", ":")).encode())


def _concordance(history):
    # Coverage is the private study's claim. Prices and counts follow
    # from the public event ledgers conditional on that claim.
    rows = []
    for x in history.values():
        rows.append(dict(events=x["events"], edges=x["edges"], list_ends=x["events"]-x["edges"],
                         rows=x["rows"], pairs=x["pairs"], repeated_demands=x["rows"]-x["pairs"],
                         positive_pairs=x["bound"]["positive"], opt=x["bound"]["lower"]))
    big = history[LARGE]
    opt = big["bound"]["lower"]
    return dict(complete=10, fixed_declines=1, verified_answers=10, historical_digests_equal=10,
                pi_digests_equal=9, private_ranges_checked=True, panel=subset.costs(rows),
                expanded_143=dict(edges=big["edges"], events=big["events"], pairs=big["pairs"],
                                  opt=opt, ratio=str(Fraction(big["events"], opt))))


def _reported(profile, history, small, panel):
    check(set(profile) == {"prices", "extra_predecessor"} and profile["prices"].keys() == prices.PRICES.keys(),
          "wrong aggregate fields")
    extra = profile["extra_predecessor"]
    check(set(extra) == {"checked", "changed", "total_event_opt_delta"} and all(map(natural, extra.values()))
          and extra["changed"] <= extra["checked"] <= 9
          and extra["changed"] <= extra["total_event_opt_delta"], "wrong ambiguity counts")
    initial = [v["bound"]["initial"] for k, v in history.items() if k != LARGE]
    fixed = sum(a == b for a, b in initial)
    values = {}
    for name, data in profile["prices"].items():
        old = small["prices"][name]
        paid, lower = old["paid"], old["historical_opt"]
        upper, count = data["upper"], data["fixed"]
        check(set(data) == {"upper", "fixed"} and natural(count) and count <= 9 and natural(upper)
              and lower <= upper <= paid and (count == 9) == (lower == upper), "wrong interval")
        if name == "events":
            check(fixed <= count and upper <= sum(b for _, b in initial)
                  and extra["total_event_opt_delta"] <= upper-lower, "wrong event refinement")
        values[name] = dict(paid=paid, lower=lower, upper=upper, fixed=count,
                            ratio_min=str(Fraction(paid, upper)), ratio_max=str(Fraction(paid, lower)),
                            lower_witness=True, upper_witness=True)
    visible = dict(requests=9, initially_fixed_events=fixed, extra_predecessor=extra, prices=values)
    return dict(dispositions=dict(digest_only=1, replayed=9), requests=10, typed_answers=10,
                typed_rows=sum(x["typed"][0] for x in history.values()), visible=visible, visible_typed=visible,
                historical=dict(full_panel=panel, matched=panel, typed_matches=panel))


def rebuild(receipt):
    check(set(receipt) == {"worker_sha256", "aggregates_sha256", "profiles"}
          and set(receipt["profiles"]) == {"request", "predicate"}, "wrong receipt")
    workers = receipt["worker_sha256"]
    check(set(workers) == {"standard", "expanded"} and all(map(digest_field, workers.values()))
          and workers["standard"] != workers["expanded"], "wrong worker digests")
    reports = {scope: dict(scope=scope, arms={}) for scope in receipt["profiles"]}
    concordance = {}
    catalog = prices.catalog()
    totals = {}
    for arm in POLICIES:
        history = subset.certified(arm)
        check(len(history) == 10, "unexpected panel")
        groups = {"all": list(history), "small": [k for k in history if k != LARGE], "large": [LARGE]}
        sums = totals[arm] = {name: prices.totals([catalog[arm, k] for k in keys]) for name, keys in groups.items()}
        concordance[arm] = _concordance(history)
        for scope, profiles in receipt["profiles"].items():
            check(set(profiles) == set(POLICIES), "wrong strategy coverage")
            reports[scope]["arms"][arm] = _reported(profiles[arm], history, sums["small"], sums["all"])
        for name in prices.PRICES:
            a, b = [reports[s]["arms"][arm]["visible"]["prices"][name] for s in ("request", "predicate")]
            check(a["upper"] >= b["upper"] and a["fixed"] <= b["fixed"], "nonmonotone pooling")
    reports["concordance"] = dict(verified=True, objective="role_root_prefix_events",
                                  historical_cut_143=True, policies=concordance)
    check(receipt["aggregates_sha256"] == {k: fingerprint(v) for k, v in reports.items()},
          "aggregate digest mismatch")
    return dict(public_ledger=totals, reconstructed_reports=reports)


def verify(path=RECEIPT):
    raw = path.read_bytes()
    check(digest(raw) == PIN, "changed aggregate receipt")
    return rebuild(json.loads(raw, object_pairs_hook=subset.unique))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("REQUEST_JSON", "PREDICATE_JSON"))
    parser.add_argument("--captures", nargs=4, type=Path,
                        metavar=("STANDARD_P", "STANDARD_M", "EXPANDED_P", "EXPANDED_M"))
    args = parser.parse_args()
    try:
        result = verify()
        if args.captures:
            check(fingerprint(compare(args.captures)) == fingerprint(result["reconstructed_reports"]["concordance"]),
                  "different recorder concordance")
        for scope, path in zip(("request", "predicate"), args.compare or ()):
            observed = json.loads(path.read_bytes(), object_pairs_hook=subset.unique)
            check(fingerprint(observed) == fingerprint(result["reconstructed_reports"][scope]),
                  "different private reconstruction")
    except Exception:
        parser.exit(1, "Aggregate verification failed. No input details emitted.\n")
    print(json.dumps(result, sort_keys=True, indent=2))
