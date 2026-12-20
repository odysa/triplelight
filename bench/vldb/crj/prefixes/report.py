"""Audit the public measurement ledger and summarize exact and capped attempts."""

from fractions import Fraction
import json
from pathlib import Path
import sys

from .capture import BUILDS, LARGE, MANIFEST, POLICIES, reference
from .measure import WIDE
from .refine import Budget


def check(condition, error):
    if not condition:
        raise ValueError(error)


def natural(n):
    return type(n) is int and n >= 0


def fingerprint(value):
    return isinstance(value, str) and len(value) == 64 and len(bytes.fromhex(value)) == 32


def validate(row, budget, expected):
    check(row["status"] == "ok" and row["typed"] == expected, "HDT mismatch")
    for k in ("edges", "events", "pairs", "rounds", "rows", "sources", "targets", "peak_bytes"):
        check(natural(row[k]), f"invalid {k}")
    work = row["events"]
    check(row["rounds"] * 2 == work >= row["edges"], "invalid event charge")
    check(max(row["sources"], row["targets"]) <= row["pairs"] <= row["rows"], "bad demand counts")
    check(row["pairs"] <= row["sources"] * row["targets"], "too many distinct demands")
    omitted = work > budget.events or row["pairs"] > budget.pairs
    check(row["trace_omitted"] is omitted, "trace cap changed")
    if omitted:
        check("trace_sha256" not in row and "bound" not in row, "inference from missing trace")
        return
    check(
        fingerprint(row["trace_sha256"])
        and fingerprint(row["demand_sha256"])
        and natural(row["reader_requests"]),
        "bad trace identity",
    )
    b = row["bound"]
    check(
        b["strategy"] == row["strategy"]
        and b["pairs"] == row["pairs"]
        and b["work"] == work
        and natural(b["positive"])
        and b["positive"] <= b["pairs"],
        "trace and dispatch disagree",
    )
    check(0 < len(b["history"]) == b["passes"] <= budget.passes, "invalid pass count")
    lo = (work + 1) // 2
    hi, extra, probes = work, 0, 0
    for i, entry in enumerate(b["history"]):
        lower, upper, inspected, compared = (
            entry[k] for k in ("lower", "upper", "extra_events", "intersection_checks")
        )
        check(all(map(natural, (lower, upper, inspected, compared))), "negative or non-integral receipt")
        check(
            lo <= lower <= upper <= hi and probes <= compared <= budget.intersections,
            "nonmonotone cut receipt",
        )
        if not i:
            check([lower, upper] == b["initial"] and inspected == 0, "invalid first cut")
        else:
            check(
                lo < hi and 0 < inspected - extra <= lo and inspected <= budget.extra_events,
                "invalid refinement",
            )
        lo, hi, extra, probes = lower, upper, inspected, compared
    check(
        (lo, hi, extra, probes) == (b["lower"], b["upper"], b["extra_events"], b["intersection_checks"]),
        "final pass changed",
    )
    check(lo == hi and b["exact"] is True and b["stopped"] == "exact", "expected a closed interval")
    check(b["ratio"] == (str(Fraction(work, lo)) if lo else None), "invalid ratio")


def summary(rows):
    work = sum(x["events"] for x in rows)
    opt = sum(x["bound"]["lower"] for x in rows)
    return dict(
        queries=len(rows),
        typed_rows=sum(x["typed"][0] for x in rows),
        original_demands=sum(x["rows"] for x in rows),
        distinct_pairs=sum(x["pairs"] for x in rows),
        work=work,
        opt=opt,
        ratio=str(Fraction(work, opt)) if opt else None,
        extra_events=sum(x["bound"]["extra_events"] for x in rows),
        checks=sum(x["bound"]["intersection_checks"] for x in rows),
        reader_requests=sum(x["reader_requests"] for x in rows),
        by_query={
            x["id"]: dict(
                events=x["events"],
                opt=x["bound"]["lower"],
                ratio=x["bound"]["ratio"],
                passes=x["bound"]["passes"],
            )
            for x in rows
        },
    )


def report(root):
    ref = reference()["answers"]
    result, missing, metadata = {}, {}, {}
    for build, revision in BUILDS.items():
        with (root / f"{build}.jsonl").open() as stream:
            meta, *lines = map(json.loads, stream)
        budget = Budget() if build == "original" else WIDE
        check(
            meta["build"] == revision and meta["budget"] == vars(budget) and meta["manifest"] == MANIFEST,
            "input drift",
        )
        for name in ["flow_sha256", "worker_sha256", "reader_sha256"]:
            check(fingerprint(meta[name]), "invalid build identity")
            if name != "worker_sha256":
                check(metadata.setdefault(name, meta[name]) == meta[name], "different verification binary")
        ids = ref if build == "original" else [LARGE]
        expected = {(arm, key) for arm in POLICIES for key in ids}
        for row in lines:
            cell = row["strategy"], row["id"]
            expected.remove(cell)
            validate(row, budget, ref[row["id"]])
            if row["trace_omitted"]:
                missing[cell] = row
            else:
                if build == "expanded":
                    for field in ("edges", "events", "rounds", "pairs", "rows", "sources", "targets", "typed"):
                        check(row[field] == missing[cell][field], "different expanded replay")
                result[cell] = row
        check(not expected, "missing attempts")
    check(len(missing) == 2 and len(result) == 2 * len(ref), "incomplete cohort")
    for key in ref:
        a, b = (result[p, key] for p in POLICIES)
        check(
            all(a[k] == b[k] for k in ("pairs", "rows", "sources", "targets", "typed", "demand_sha256"))
            and a["bound"]["positive"] == b["bound"]["positive"],
            "different demand or answer",
        )
        check(b["bound"]["lower"] <= a["bound"]["lower"], "meeting optimum increased")
    return dict(
        attempts=len(missing) + len(result),
        omitted=len(missing),
        certified=len(result),
        policies={p: summary([result[p, key] for key in sorted(ref)]) for p in POLICIES},
    )


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2))
