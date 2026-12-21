"""Ordered comparison with incidence, moving orientations and direct endpoint postings."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import disagreement_shapes as conflict
from . import two_ends
from .front_panel import _digest
from .lane_panel import _data_for
from .run_panel import Ordered
from .witness_audit import Watch
from .witness_join import solve
from .witness_shapes import chronology, overlap, overlap_prices


def _plans():
    yield "raw", dict(mode="off", direct="none")
    for mode in ("lean", "fixed", "eager", "defer", "sample", "memo"):
        yield mode, dict(mode=mode)
    yield "seed", dict(mode="defer", direct="seed")
    for direct in ("none", "old", "fresh"):
        yield direct, dict(mode="lean", direct=direct)


def _checked(result):
    s = Counter(result)
    if (s["old_appends"] > s["old_filter"] or s["old_filter"] > s["incidences"]
            or s["seed_scans"] > s["registered"]
            or s["old_scans"] > s["old_appends"] or s["fresh_lookups"] > s["incidences"]
            or s["prefix_visits"] > s["incidences"] or s["registered"] > s["incidences"]
            or s["retirement_scans"] > s["registered"] or s["pending_reads"] != s["pending_writes"]
            or s["activation_visits"]+s["pending_writes"] > s["incidences"]
            or s["projected"] > 2*s["incidences"]
            or s["tail_erases"] > s["tail_writes"]
            or s["moving_in_heap"] > s["moves"]+s["resamples"]):
        raise ArithmeticError(("work not charged", result))
    s["direct_work"] = sum(s[k] for k in ("old_filter", "old_appends", "old_lookups",
                                           "old_scans", "fresh_lookups"))
    s["heap_accesses"] = sum(s[k] for k in ("heap_reads", "heap_writes",
                                             "position_reads", "position_writes"))
    return s


def _consistent(arms):
    lean = arms["lean"]
    for rule, trial in arms.items():
        if (rule not in ("incidence", "raw", "none", "fresh", "old")
                and trial["calls"] != lean["calls"]):
            raise ArithmeticError("orientation changed calls")
        if (rule in ("none", "fresh", "old")
                and trial["calls"] != lean["calls"]+trial["free_contacts"]):
            raise ArithmeticError("unpriced direct endpoint")
        if rule in ("defer", "memo") and (
                trial["moves"] != lean["moves"]
                or trial["tail_scans"]+trial["guard_saved"] != lean["tail_scans"]):
            raise ArithmeticError("changed logical incidence price")
    if "sample" in arms and arms["sample"]["dynamic_opt"] != arms["defer"]["dynamic_opt"]:
        raise ArithmeticError("policy changed dynamic comparator")


def panel():
    root = Path(__file__).resolve().parents[3]/"results"/"crj-rectangle-proof"
    totals, emitted = {}, False
    for row in map(json.loads, (root/"disagreement-panel.jsonl").read_text().splitlines()):
        if "totals" in row:
            yield dict(totals=totals)
            emitted = True
            continue
        g, a, b = _data_for(row)
        previous = row["fixed"]["arms"]["defer"]
        arms = {}
        for mode, opts in [("incidence", None), *_plans()]:
            watch = Watch(g)
            if opts is None:
                trial = Counter(two_ends.solve(
                    watch, a, b, width=row["width"], layout="packed", compressed=True))
            else:
                trial = _checked(solve(watch, a, b, **opts))
            if (trial["count"] != previous["count"] or trial["paid"] != previous["paid"]
                    or _digest(watch.log) != row["ordered_sha256"]):
                raise ArithmeticError(("changed chronology", row["name"], mode))
            if not emitted:
                tally = totals.setdefault(mode, Counter())
                tally.update(fewer=trial["calls"] < previous["calls"],
                             more=trial["calls"] > previous["calls"])
                tally.update({k: v for k, v in trial.items() if type(v) is int and k != "count"})
            arms[mode] = trial
        _consistent(arms)
        yield dict(name=row["name"], n=row["n"], cells=row["cells"], width=row["width"],
                   previous=previous["calls"], ordered_sha256=row["ordered_sha256"], arms=arms)


def many(n, d, *, wide=False):
    """Prohibit access to reference prefix tables. Price individual operations."""
    formula = overlap_prices(n, d)
    g, a, b = overlap(n, d)
    arms = {}
    for mode in (("memo",) if wide else ("fixed", "lean", "defer", "memo")):
        watch = Ordered(g, chronology(n, d))
        s = _checked(solve(watch, a, b, order="row", mode=mode))
        digest = watch.digest()
        if (s["paid"] != formula["events"] or s["count"] != n*n or s["calls"] != formula["calls"]
                or mode == "defer" and (s["extra_hits"] != formula["extra"]
                                        or s["dynamic_opt"] != formula["owner_opt"])
                or mode == "memo" and (s["tail_scans"] != formula["memo"]
                                       or s["tail_scans"]+s["guard_saved"] != formula["owner_opt"])):
            raise ArithmeticError(("overlap mismatch", formula, mode, s))
        arms[mode] = s
    if not wide:
        _consistent(arms)
    return dict(family="overlap", n=n, d=d, cells=n*n, formula=formula,
                ordered_sha256=digest, arms=arms)


def hostile(n):
    g, a, b = conflict.crossed(n)
    paid, opt = conflict.prices(n)
    arms = {}
    for mode in ("fixed", "lean", "defer", "memo", "sample"):
        watch = Ordered(g, conflict.expected(n))
        s = _checked(solve(watch, a, b, guard=(0, 1), mode=mode))
        if s["paid"] != paid or s["count"] != n*n:
            raise ArithmeticError("conflict mismatch")
        digest = watch.digest()
        arms[mode] = s
    _consistent(arms)
    return dict(family="crossed", n=n, cells=n*n, events=paid, event_opt=opt,
                ordered_sha256=digest, arms=arms)


def families(wide):
    if wide:
        for d in (2, 4):
            yield many(32768, d, wide=True)
    else:
        for n in (24, 127, 384):
            yield hostile(n)
            for d in (1, 2, 4, 8):
                yield many(n, d)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("panel", "overlap", "wide"), default="panel")
    args = parser.parse_args()
    for row in panel() if args.suite == "panel" else families(args.suite == "wide"):
        print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
