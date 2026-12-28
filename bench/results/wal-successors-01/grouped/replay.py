"""Read-only analysis of paired elapsed durations. Reproduce both result tables."""
from collections import defaultdict
from fractions import Fraction
from math import prod
from pathlib import Path
from statistics import geometric_mean, median
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence import CASES, ORDER, QUERIES, ROOT, SCREEN, check, load, logical, verify_manifest


def rank(values, p):
    return values[(p * len(values) - 1) // 100]


def ratio_summary(a, d):
    ratios = [y/x for x, y in zip(a, d, strict=True)]
    return dict(A_median=median(a), D_median=median(d), median=median(ratios),
                gm=geometric_mean(ratios), low=min(ratios), high=max(ratios),
                AD_gm=geometric_mean(r for order, r in zip(ORDER, ratios) if order == "AD"),
                DA_gm=geometric_mean(r for order, r in zip(ORDER, ratios) if order == "DA"),
                wins=sum(r < 1 for r in ratios), ties=ratios.count(1), losses=sum(r > 1 for r in ratios))


def scopes(case, query):
    shape = case.split("-")[0]
    yield "pool", "all"
    yield "shape", shape
    yield "case", case
    yield "query", query
    yield "cell", case + "." + query
    if case != "upper-1024":
        yield "pool", "rest"
    if shape not in ("upper", "tie", "zip"):
        yield "pool", "other_shapes"
    if query == "full":
        yield "pool", "controls"
    else:
        yield "objects", case
        yield "pool", "all_objects"
        yield "pool", "main" if case == "upper-1024" else "other_objects"


def times(records, warm, include_json):
    cells = defaultdict(lambda: ([], []))
    for (b, arm), calls in records.items():
        for call in calls:
            if bool(call.repetition) == warm:
                duration = call.ns + (call.encode if include_json else 0)
                cells[call.case, call.query, b][arm == "D"].append(duration)
    buckets = defaultdict(lambda: [([], []) for _ in ORDER])
    for (case, query, b), (a, d) in cells.items():
        for key in scopes(case, query):
            left, right = buckets[key][b]
            left.extend(a)
            right.extend(d)
    return buckets


def series(pairs, f=sum):
    return [f(a) for a, _ in pairs], [f(d) for _, d in pairs]


def score(pairs):
    a, d = series(pairs)
    s = dict(n=len(pairs[0][0]), **ratio_summary(a, d))
    for p in (50, 95, 99):
        qa, qd = series(pairs, lambda values: rank(sorted(values), p))
        tail = ratio_summary(qa, qd)
        s.update({f"p{p}_{k}": tail[k] for k in ("A_median", "D_median", "median", "losses", "high")})
    delta = [y-x for left, right in pairs for x, y in zip(left, right, strict=True)]
    s.update(call_wins=sum(x < 0 for x in delta), call_ties=delta.count(0),
             call_losses=sum(x > 0 for x in delta), largest_delta_ns=max(delta))
    return s


def exact(pairs):
    return [Fraction(sum(d), sum(a)) for a, d in pairs]


def screening(buckets):
    main = exact(buckets["pool", "main"])

    def geometric_test(name, key):
        xs = exact(buckets["pool", name])
        return prod(xs) <= Fraction(SCREEN[key]) ** len(xs)

    return dict(primary_median=median(main) <= Fraction(SCREEN["primary_median_max"]),
                primary_wins=sum(x < 1 for x in main) >= SCREEN["primary_wins_min"],
                other_cases=geometric_test("rest", "other_cases_geomean_max"),
                controls=geometric_test("controls", "control_geomean_max"))


def process(runs):
    return {field: ratio_summary(*([getattr(runs[b, arm], field) for b in range(12)]
                                   for arm in "AD")) for field in ("wall_cs", "peak_bytes", "open_ns")}


def sensitivity(buckets):
    # Weight each fixture once. Also compare each of the nine logical classes once.
    def gm(key):
        return geometric_mean(map(float, exact(buckets[key])))

    cases = {c: gm(("case", c)) for c in CASES}
    cells = {k: gm((kind, k)) for kind, k in buckets if kind == "cell"}
    same = defaultdict(list)
    for c, v in cases.items():
        same[logical(c)].append(v)
    baseline = sum(series(buckets["pool", "all"])[0])
    weights = {k: sum(series(buckets[kind, k])[0])/baseline
               for kind, k in (("shape", "upper"), ("shape", "tie"), ("shape", "zip"),
                               ("pool", "main"), ("pool", "controls"), ("pool", "other_shapes"))}

    def details(values):
        slower = {k: v for k, v in sorted(values.items()) if v > 1}
        return dict(n=len(values), gm=geometric_mean(values.values()), median=median(values.values()),
                    slower=len(slower), regressions=slower)

    return dict(equal_case=details(cases), equal_cell=details(cells),
                equal_logical_class=details({k: geometric_mean(v) for k, v in same.items()}),
                baseline_share=weights)


def worst(records, warm):
    matched = []
    for b in range(12):
        pairs = zip(records[b, "A"], records[b, "D"], strict=True)
        for i, (a, d) in enumerate(pairs):
            if bool(a.repetition) == warm:
                matched.append(dict(block=b, order=ORDER[b], case=a.case, query=a.query,
                                    repetition=a.repetition, slot=a.slot, index=i,
                                    A_ns=a.ns, D_ns=d.ns, ratio=d.ns/a.ns, delta_ns=d.ns-a.ns))
    return {k: sorted(matched, key=lambda r: r[k], reverse=True)[:3]
            for k in ("ratio", "delta_ns")}


def rounded(data):
    if isinstance(data, dict):
        return {k: rounded(v) for k, v in data.items()}
    if isinstance(data, list):
        return [rounded(v) for v in data]
    return round(data, 9) if type(data) is float else data


def analyze(runs, records, audit):
    summary = dict(checks=audit, process=process(runs), first_regressions=worst(records, False),
                   warm_regressions=worst(records, True))
    table = []
    for warm in (False, True):
        for encoded in (False, True):
            period = "warm" if warm else "first"
            endpoint = "query_json" if encoded else "query"
            buckets = times(records, warm, encoded)
            results = {}
            for (kind, name), pairs in sorted(buckets.items()):
                stats = score(pairs)
                table.append(dict(period=period, endpoint=endpoint, scope=kind, name=name, **stats))
                if kind == "pool":
                    results[name] = {k: stats[k] for k in
                                     ("A_median", "D_median", "median", "gm", "wins", "ties", "losses",
                                      "call_wins", "call_ties", "call_losses", "p50_median",
                                      "p95_median", "p99_median")}
            summary[period + "_" + endpoint] = results
            if warm and not encoded:
                summary["screen"] = screening(buckets)
                summary["warm_weighting"] = sensitivity(buckets)
                summary["paired_totals_ns"] = {k: [[sum(a), sum(d)] for a, d in buckets["pool", k]]
                                                for k in ("main", "rest", "controls", "all")}
    return rounded(summary), rounded(table)


def render():
    summary, table = analyze(*load())
    report = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n"
    lines = ["\t".join(table[0])]
    lines.extend("\t".join(map(str, row.values())) for row in table)
    return report, "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", choices=["report", "breakdown"])
    choice = parser.parse_args().show
    if not choice:
        verify_manifest()
    report, table = render()
    if choice:
        sys.stdout.write(report if choice == "report" else table)
    else:
        check(report.encode() == (ROOT / "report.json").read_bytes(), "summary differs")
        check(table.encode() == (ROOT / "breakdown.tsv").read_bytes(), "breakdown differs")
        outcome = json.loads(report)
        print(json.dumps(dict(checks=outcome["checks"], screen=outcome["screen"]), sort_keys=True))


if __name__ == "__main__":
    main()
