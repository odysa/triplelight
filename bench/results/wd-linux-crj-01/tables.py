"""Generate the descriptive report or export every full-sweep attempt as TSV."""

from collections import Counter
import csv
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay import SCORE, read, require, score, wire

COMPARISONS = ("primary", "source_drift", "same_trial")


def table(columns, rows):
    print("| " + " | ".join(columns.split()) + " |")
    print("| " + " | ".join(["---"] + ["---:"] * (len(columns.split()) - 1)) + " |")
    for row in rows:
        require(len(row) == len(columns.split()), "table width")
        print("| " + " | ".join(map(str, row)) + " |")


def export(jobs, records):
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(
        [
            "sweep",
            "case",
            "slot",
            "status",
            "grade",
            "rows",
            "blank_labels",
            "native_ns",
            "wall_ns",
            "bytes",
            "observed_rows",
        ]
    )
    for name, job in jobs.items():
        for row in job["samples"]:
            writer.writerow([name, records[row[0] - 1]["case"], *row])


def clocks(modes, service, windows):
    for api, panels in modes.items():
        for arm, tag, side in (
            ("M", "primary", "a"),
            ("N", "same_trial", "a"),
            ("S", "same_trial", "b"),
        ):
            a = panels[tag]["panels"]["all"]["common"][side]
            name = "full-" + arm + "-" + api
            wall = service[name]["all_wall_ns"]
            driver = windows[name]["driver_ns"]
            yield [
                api,
                arm,
                a["n"],
                *(
                    f"{s[p] / 1e6:.3f}"
                    for s in (a, wall)
                    for p in ("p50", "p95", "p99")
                ),
                f"{a['sum'] / 1e9:.3f}",
                f"{driver / 1e9:.3f}",
                f"{a['n'] * 1e9 / driver:.5f}",
            ]


def effects(modes):
    for api, p in modes.items():
        for name in COMPARISONS:
            z = p[name]
            counts = z["sensitivity"]["all"]
            metrics = z["panels"]["all"]
            a, b = metrics["common"]["sum_ratio_a_b"]
            require(counts["score"] == metrics["common"], "different cohorts")
            yield [
                api,
                z["A"] + "→" + z["B"],
                f"{a / b:.5f}",
                f"{(a - b) / 1e9:+.3f}",
                counts["faster"],
                counts["slower"],
                counts["ties"],
                len(metrics["improvements"]),
                len(metrics["regressions"]),
                f"{counts['positive_savings_ns'] / 1e9:.3f}",
                f"{-counts['negative_savings_ns'] / 1e9:.3f}",
            ]


def stratified(modes):
    for api, p in modes.items():
        for label in (
            "all",
            "largest_four",
            "without_four",
            "without_crj",
            "outside_prior",
            "compiled",
            "outside_diagnostic",
            "without_gate",
        ):
            left, base = (
                p[name]["panels"][label] for name in ("primary", "same_trial")
            )
            m, s = left["common"]["sum_ratio_a_b"]
            n, t = base["common"]["sum_ratio_a_b"]
            require(s == t and s > 0, "different S populations")
            yield [
                api,
                label,
                base["assigned"],
                base["common"]["a"]["n"],
                f"{m / s:.5f}",
                f"{n / s:.5f}",
                f"{(n - s) / 1e9:+.3f}",
            ]


def waves(modes, jobs):
    for api, p in modes.items():
        for tag in COMPARISONS:
            z = p[tag]
            first, second = (jobs["full-" + z[x] + "-" + api] for x in ("A", "B"))
            times = Counter()
            absent = left_zero = right_zero = 0
            for a, b in zip(first["samples"], second["samples"], strict=True):
                require(a[0] == b[0] and a[2] == b[2], "unpaired requests")
                times["same" if a[1] == b[1] else "changed"] += a[6] - b[6]
                times[a[2]] += a[6] - b[6]
                if a[5] is None or b[5] is None:
                    absent += 1
                else:
                    times["native"] += a[5] - b[5]
                    if a[2] == "match":
                        left_zero += a[5] == 0 < b[5]
                        right_zero += b[5] == 0 < a[5]
            total = first["window"][0] - second["window"][0]
            times["outside"] = total - times["same"] - times["changed"]
            saved = [
                times[k]
                for k in (
                    "match",
                    "unverified",
                    "incomplete",
                    "same",
                    "changed",
                    "outside",
                )
            ]
            require(sum(saved[:3]) == sum(saved[3:5]), "wall balance")
            yield [
                api,
                z["A"] + "→" + z["B"],
                *(f"{v / 1e9:+.3f}" for v in [*saved, total]),
                len(first["samples"]) - absent,
                f"{times['native'] / 1e9:+.3f}",
                left_zero,
                right_zero,
            ]


def changes(modes, jobs, records):
    for api, p in modes.items():
        for tag in COMPARISONS:
            view = p[tag]
            x, y = view["A"], view["B"]
            left, right = (jobs["full-" + arm + "-" + api]["samples"] for arm in (x, y))
            for i in view["panels"]["all"]["transitions"]["changes"]:
                a, b = left[i - 1], right[i - 1]
                yield [
                    api,
                    x + "→" + y,
                    i,
                    records[i - 1]["case"],
                    a[1],
                    b[1],
                    f"{(a[6] - b[6]) / 1e9:+.6f}",
                ]


def outcomes(windows):
    keys = (
        "memory_limit timeout oversized_bytes oversized_rows unsupported_bnode".split()
    )
    for name, w in windows.items():
        if not name.startswith("full-"):
            continue
        states = w["statuses"]
        yield [
            name,
            w["attempted"],
            w["verified"],
            states["ok"] - w["verified"],
            *(states.get(k, 0) for k in keys),
            w["segments"],
            f"{w['leaf_peak'] / 2**30:.3f}",
        ]


def diagnostic(packet):
    for job in packet["series"]:
        if job["name"].startswith("diagnostic-S-"):
            positive = all_events = hits = verified = other = 0
            for row in job["samples"]:
                events = sum(e for k, e in row[5] if k == "eligible")
                positive += events > 0
                hits += bool(row[5])
                all_events += events
                if row[2] == "match":
                    verified += events
                else:
                    other += events
            yield [
                job["name"],
                len(job["samples"]),
                hits,
                positive,
                all_events,
                verified,
                other,
            ]


def report(packet, report, jobs, records):
    modes = report["modes"]
    windows = report["replay"]["sessions"]
    print("""# Six full WDBench sweeps

Generated with `python3 -IBS tables.py`. M is earlier stock, N is trial stock and S enables saturated CRJ on the same trial binary. Each arm ran once per API in fixed order. A positive saving favors the arm on the right.

## Response and service times

Native percentiles and sums cover the common verified answers. Wall percentiles cover all 2,658 attempts. All percentiles use nearest rank and milliseconds. Sums and driver intervals use seconds. Throughput counts verified answers per driver second.
""")
    table(
        "API Arm Verified p50 p95 p99 Wall50 Wall95 Wall99 Sum Driver Throughput",
        clocks(modes, report["service"], windows),
    )
    print("""
## Gains and losses

Ratios divide the first arm's native sum by the second. Large wins and losses use a strict 1.5× threshold. Gross gain and gross loss give the two unsigned components of the net saving in seconds.
""")
    table(
        "API Arms Ratio Saved Wins Losses Ties LargeWins LargeLosses Gain Loss",
        effects(modes),
    )
    print("""
## Sensitivity to query selection

Panels overlap. The four cases are the frozen intersection of the CRJ and tail panels. The other exclusions use each named panel's full membership. The compiled panel reflects a historical static screen. It cannot establish runtime dispatch.
""")
    table("API Panel Assigned Verified M/S N/S N−S(s)", stratified(modes))
    print("""
## Request cost across all attempts

The first three savings columns split request wall time by grade. Same and changed split the very same wall time by outcome transition. Outside counts the rest of the driver interval. All differences are seconds. Paired counts attempts with both native clocks. Native reports their aggregate saving. Left0 and Right0 count strict matches with only that clock equal to zero.
""")
    table(
        "API Arms Matched Unverified Incomplete Same Changed Outside Driver Paired Native Left0 Right0",
        waves(modes, jobs),
    )
    print("""
### All transitions between outcomes

Wall savings from a timeout that became a refusal still describe a failed query.
""")
    table("API Arms Slot Case From To Saved(s)", changes(modes, jobs, records))
    print("""
## Failures and memory

Other counts completed answers lacking a registered reference. Peak is the largest worker cgroup memory peak in GiB, including charged file pages.
""")
    table(
        "Sweep Assigned Verified Other Memory Timeout Bytes Rows Blanks Segments Peak",
        outcomes(windows),
    )
    print("""
## Separate diagnostic sessions

Dispatch counts cases with any reported batch. Active counts cases with positive eligible work. The final columns partition eligible events by registered match. These sessions do not contribute to the timings.
""")
    table(
        "Sweep Assigned Dispatch Active Events VerifiedEvents OtherEvents",
        diagnostic(packet),
    )


if __name__ == "__main__":
    packet, records = read()
    result = score(packet, records)
    require(sha256(wire(result)).hexdigest() == SCORE, "recorded score changed")
    jobs = {j["name"]: j for j in packet["series"] if j["name"].startswith("full-")}
    if sys.argv[1:] == ["--tsv"]:
        export(jobs, records)
    elif len(sys.argv) == 1:
        report(packet, result, jobs, records)
    else:
        raise SystemExit("tables.py [--tsv]")
