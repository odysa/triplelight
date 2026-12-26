"""Verify all nine captures and optionally write complete tables to a new directory."""

import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
from pathlib import Path
import sys

if __package__:
    from . import evidence, match, oracle as o, workload as w
else:
    import evidence
    import match
    import oracle as o
    import workload as w


COSTS = (
    "F",
    "U",
    "R",
    "charged",
    "distinct",
    "query_peak",
    "search_peak",
    "scratch",
    "union",
    "watermark",
    "trace_query_peak",
    "trace_search_peak",
)
TARGETS = {7: ("charged",), 8: ("distinct",), 11: ()}
KEY = ("panel", "version", "case", "side", "meeting")


def rate(work, optimum):
    ratio = Fraction(work, optimum)
    return f"{ratio.numerator}/{ratio.denominator}"


def pricing(panel, version, row, off):
    work, opt = row["work"], row["optimum"]
    key = dict(
        panel=panel, version=version, case=row["case"], side=row["side"], meeting=row["meeting"]
    )
    result = dict(
        key,
        **{k: v for k, v in work.items() if k not in ("cap_m", "blocked_at")},
        cap_m=work.get("cap_m"),
        blocked_at=" ".join(map(str, work["blocked_at"])),
        **row["memory"],
        trace_query_peak=row["trace_memory"]["query_peak"],
        trace_search_peak=row["trace_memory"]["search_peak"],
        off_query_peak=off,
        query_peak_minus_off=row["memory"]["query_peak"] - off,
        opposite_end=opt["opposite_end"],
        closure_cost=opt["closure_cost"],
        closure_vertices=opt["union_vertices"],
        factor_m=row["factor_m"],
        posting_heads=row["posting_heads"],
        visits=row["visits"],
        extensions=row["extensions"],
        trace_sha256=row["tape_sha256"],
    )
    for k in (
        "skipped_vertices",
        "pending_skips",
        "edges",
        "list_ends",
        "certificate_roots",
        "sealed",
        "composed_roots",
        "redundant_roots",
        "positive_after_skip",
    ):
        result[k] = row["meter"][k]
    for why in ("forward", "reverse", "meet", "exhaust", "seal"):
        result["by_" + why] = row["reasons"].get(why, 0)
    for name in ("fixed", "reordered", "distinct"):
        metric = "distinct" if name == "distinct" else "charged"
        best, depth = opt[name]
        result["opt_" + name] = best
        result["cut_" + name] = depth
        result["ratio_" + name] = rate(work[metric], best)
        for count in ("declared", "paid"):
            result[f"{name}_within_{count}"] = o.bound(work[metric], best, work[count + "_roots"])
    for metric, fit in row["within_one_plus_sqrt"].items():
        result[metric + "_fit"] = fit
        result[metric + "_required"] = metric in TARGETS.get(version, ("charged", "distinct"))
    return result


def changes(prices):
    """Hold direction, case and evidence rule fixed across clock contrasts."""
    lookup = {tuple(row[k] for k in KEY): row for row in prices}
    o.same(len(lookup), len(prices), "repeated price")
    comparisons = []
    for key, row in sorted(lookup.items()):
        panel, version, case, side, meeting = key
        others = [(v, meeting) for v in o.VERSIONS[panel] if v > version]
        if not meeting:
            others.append((version, True))
        for new_version, new_meeting in others:
            after = lookup[panel, new_version, case, side, new_meeting]
            comparisons.append(
                dict(
                    panel=panel,
                    case=case,
                    side=side,
                    before=version,
                    after=new_version,
                    before_meeting=meeting,
                    after_meeting=new_meeting,
                    **{field: after[field] - row[field] for field in COSTS},
                )
            )
    o.same(len(comparisons), 404, "price contrast count")
    return comparisons


def spreads(changes):
    """Retain all signed increases, equalities and decreases, including every unfavorable extreme."""
    groups = {}
    names = ("panel", "before", "after", "before_meeting", "after_meeting")
    for delta in changes:
        groups.setdefault(tuple(delta[k] for k in names), []).append(delta)
    for key, group in sorted(groups.items()):
        for metric in COSTS:
            values = [g[metric] for g in group]
            yield dict(
                zip(names, key, strict=True),
                measure=metric,
                cases=len(group),
                lower=sum(v < 0 for v in values),
                same=values.count(0),
                higher=sum(v > 0 for v in values),
                minimum=min(values),
                maximum=max(values),
                signed_sum=sum(values),
            )


def run(with_steps=False):
    cap = evidence.Capture()
    blocks = []
    for ref in cap.index["blocks"]:
        try:
            blocks.append(evidence.audit_block(cap, ref, with_steps))
        except match.ERRORS as exc:
            raise ValueError(f"{ref['panel']} v{ref['version']} failed — {exc}") from exc
    cap.finish()
    report = match.compare(blocks)
    calls, prices, steps = [], [], []
    for block in blocks:
        panel, version = block["source_schema"], block["version"]
        calls.extend(dict(panel=panel, version=version, **r) for r in block["calls"])
        off = {
            (r["case"], r["side"]): r["query_peak"] for r in block["calls"] if r["kind"] == "off"
        }
        for r in block["results"]:
            p = pricing(panel, version, r, off[r["case"], r["side"]])
            prices.append(p)
            if with_steps:
                (tape,) = evidence.lines(cap.blob(r["tape_sha256"]))
                steps.append(dict({k: p[k] for k in KEY}, tape=tape, steps=r["steps"]))
    counts = Counter(r["kind"] for r in calls)
    dispositions = Counter(r["status"] for r in calls)
    o.same(
        counts,
        dict(tiny=280, meter=280, off=226, mixed=26, timeout=26, memory_limit=26),
        "workload",
    )
    o.same(dispositions, dict(ok=812, timeout=26, memory_limit=26), "dispositions")
    work = {
        k: sum(p[k] for p in prices)
        for k in ("F", "U", "R", "edges", "list_ends", "skipped_vertices", "certificate_roots")
    }
    o.same(work["F"] + work["R"], work["edges"] + work["list_ends"], "delivery counts")
    misses = [
        dict({k: p[k] for k in KEY}, price=k, required=p[k + "_required"])
        for p in prices
        for k in ("charged", "distinct")
        if not p[k + "_fit"]
    ]
    o.expect(not any(row["required"] for row in misses), "required bound violated")
    deltas = changes(prices)
    reports = [{k: v for k, v in b.items() if k not in ("calls", "results")} for b in blocks]
    report.update(
        schema="common-goal-replay-1",
        pins_sha256=evidence.INDEX,
        blocks=reports,
        kinds=counts,
        statuses=dispositions,
        work=work,
        diagnostics_outside=misses,
        deltas=len(deltas),
    )
    return report, calls, prices, deltas, steps


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(out, evidence_set, inputs):
    report, calls, prices, deltas, steps = evidence_set
    out.mkdir(parents=True, exist_ok=False)
    for key, rows in (
        ("outcomes", calls),
        ("prices", prices),
        ("deltas", deltas),
        ("contrasts", list(spreads(deltas))),
    ):
        write_csv(out / (key + ".csv"), rows)
    if steps:
        with (out / "steps.jsonl").open("xb") as stream:
            for row in steps:
                stream.write(o.encode(row) + b"\n")
    if inputs:
        root = out / "inputs"
        root.mkdir()
        for panel in o.VERSIONS:
            (root / (panel + ".nt")).write_bytes(w.graph_bytes(panel))
        for case in (*w.CASES[match.ONLINE], "mixed"):
            for side in ("forward", "reverse"):
                (root / f"{case}.{side}.rq").write_bytes(w.query(case, side))
    (out / "summary.json").write_text(
        json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write summary and CSV tables to a new directory")
    parser.add_argument(
        "--steps", action="store_true", help="include reconstructed step keys and purchases"
    )
    parser.add_argument(
        "--inputs", action="store_true", help="include N-Triples and all SPARQL texts"
    )
    args = parser.parse_args()
    if (args.steps or args.inputs) and not args.out:
        parser.error("--steps and --inputs require --out")
    try:
        data = run(args.steps)
        if args.out:
            export(args.out, data, args.inputs)
    except match.ERRORS as exc:
        print(f"Replay failed — {exc}", file=sys.stderr)
        return 1
    report = data[0]
    for field in ("totals", "kinds", "statuses", "work"):
        print(field, o.encode(report[field]).decode("ascii"))
    print("matched repeats", report["comparisons"])
    print("signed contrasts", report["deltas"])
    print(
        "outside diagnostic factor",
        dict(Counter((x["version"], x["price"]) for x in report["diagnostics_outside"])),
    )
    print("All required checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
