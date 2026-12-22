"""Replay linked deadlines, heap controls and compact-graph measurements."""

import argparse
from collections import defaultdict
from pathlib import Path

from contact_activation_report import quantile
from contact_demo import checksum, require
from contact_memory_report import completion, profile
from contact_report import table
from contact_rent_yago import read
import contact_thread as study
import contact_thread_units as units
import contact_thread_weighted as weighted

DIGESTS = {
    "units": "5bd38a5f4a51a026c904bc01302c47a807aa05130ea4640832a5b25eaa9d3120",
    "weighted": "c243a3566c8349a08c7622e4311c867aff8a9e91f59609246efe549ba8802a07",
    "classes": "0d7b47d000e55d388afdb896bcdff5df6ea151619d3dbad367eea19222ef56c7",
    "degree-64": "dd83f93c435965f3e7eae433b38418640d08457700c162105e9909cd45141169",
    "degree-128": "ca0b9ebc6f675178bf522faf1d986f0f269615c9cadae244f8d82dbc317f3f38",
}


def load(root, name):
    p = root / (name + ".json.gz")
    require(checksum(p.read_bytes()) == DIGESTS[name], "different capture")
    return read(p)


def costs(data):
    for case in data["runs"]["control"]:
        if case["limit"] is not None:
            continue
        name, n, column, d = (case[k] for k in ("family", "n", "column", "receipt"))
        yield (
            name,
            n,
            "column" if column else "row",
            d["contact_policy"],
            d["events"],
            d["pairs"],
            d["peak_bytes"],
            *(
                d.get(k, 0)
                for k in (
                    "park_count",
                    "park_peak",
                    "park_bytes",
                    "thread_drains",
                    "thread_passes",
                    "thread_moved",
                )
            ),
        )


def pressure(data):
    for layout, runs in sorted(data["runs"].items()):
        by_case = defaultdict(dict)
        for r in runs:
            if r["limit"] is not None:
                d = r["receipt"]
                by_case[r["family"], r["limit"]][d["contact_policy"]] = d
        for (name, limit), plans in sorted(by_case.items()):

            def receipt(d):
                label = "stop" if d["fallback"] else "ok"
                return f"{label} / {d['peak_bytes']} / {d['events']} / {d['pairs']}"

            yield layout, name, limit, *(receipt(plans[p]) for p in units.PLANS)


def summaries(data):
    for layout, runs in sorted(data["runs"].items()):
        for policy in units.PLANS:
            selected = [
                r["receipt"]
                for r in runs
                if r["limit"] is not None and r["receipt"]["contact_policy"] == policy
            ]
            failed = [d for d in selected if d["fallback"]]
            yield layout, policy, len(selected), len(failed), sum(d["events"] for d in failed)


def matched(data):
    groups = defaultdict(dict)
    for r in data["rows"]:
        if r["mode"] == "ids" and r["call"] == 0 and r["status"] == "ok" and r["factor_path"]:
            groups[r["name"], r["sweep"]][r["plan"]] = r["dispatch_path"][0]
    for (name, sweep), controls in sorted(groups.items()):
        if set(controls) == set(study.ARMS):
            yield name, sweep, *(controls[p] for p in study.ARMS)


def aggregate(scope, data):
    for s in ("row", "column"):
        rows = [(a, b, c) for _, axis, a, b, c in matched(data) if s == axis]
        yield (
            scope,
            s,
            len(rows),
            sum(c["events"] for _, _, c in rows),
            sum(a["pairs"] for a, _, _ in rows),
            sum(c["pairs"] for _, _, c in rows),
            sum(b["peak_bytes"] > c["peak_bytes"] for _, b, c in rows),
            sum(b["peak_bytes"] < c["peak_bytes"] for _, b, c in rows),
            sum(a["peak_bytes"] < c["peak_bytes"] for a, _, c in rows),
            *(
                sum(c[k] for _, _, c in rows)
                for k in (
                    "thread_active",
                    "park_count",
                    "thread_drains",
                    "thread_passes",
                    "thread_moved",
                )
            ),
        )


def examples(scope, data):
    for name, s, a, b, c in matched(data):
        if scope == "classes" and c["park_count"] == 0:
            continue
        yield (
            scope,
            name,
            s,
            a["pairs"],
            c["pairs"],
            a["peak_bytes"],
            b["peak_bytes"],
            c["peak_bytes"],
            b["park_bytes"],
            c["park_bytes"],
            c["park_count"],
            c["thread_moved"],
        )


def paired_clocks(panels, arms):
    """Retain a label only when each plan serves both calls without a restart."""
    for scope, data in panels.items():
        records = defaultdict(dict)
        for r in data["rows"]:
            if r["status"] == "ok":
                records[r["mode"], r["sweep"], r["name"]][r["plan"], r["call"]] = r
        for mode in ("ids", "http"):
            for sweep in ("row", "column"):
                selected = [
                    d
                    for (m, s, _), d in records.items()
                    if (m, s) == (mode, sweep)
                    and len(d) == 2 * len(arms)
                    and all(d[p, 0]["start"] == d[p, 1]["start"] for p in arms)
                ]
                for plan in arms:
                    clocks = []
                    for call in (0, 1):
                        times = [d[plan, call][mode + "_ns"] for d in selected]
                        clocks.extend(
                            f"{quantile(times, q):.3f}" if times else "—" for q in (50, 95, 99)
                        )
                    yield scope, mode, sweep, plan, len(selected), *clocks


def repeat_table(panels, arms):
    print("\nEach worker receives two consecutive calls per label. The next table")
    print("keeps labels completed on both calls without a restart under every arm.")
    print("The first call can benefit from earlier labels and filesystem caches.")
    print("Values are milliseconds. F and R denote first and repeated calls.\n")
    table(
        "Panel Mode Sweep Plan Labels F50 F95 F99 R50 R95 R99".split(), paired_clocks(panels, arms)
    )


def render(root):
    cases = load(root, "units")
    totals = units.verify(cases)
    queries = weighted.verify(load(root, "weighted"))
    panels = {}
    for scope, cap in [("classes", None), (64, 64), (128, 128)]:
        d = load(root, "classes" if cap is None else f"degree-{cap}")
        study.verify(d, cap)
        panels[scope] = d
        for key in ("source", "tree", "binaries", "compiler", "db"):
            require(panels["classes"]["meta"][key] == d["meta"][key], "different native input")
    print("# Reusing detached words for ordered deadlines\n")
    print(f"Native revision `{study.SOURCE}`.\n")
    table(["Archive", "SHA-256"], [(k + ".json.gz", v) for k, v in DIGESTS.items()])
    print("\n## Synthetic and weighted controls\n")
    print(
        f"Verified {totals['complete']} completed runs and {totals['refused']} interrupted prefixes."
    )
    print("Tiny and Shared count the original and multiple-group weighted query cases.\n")
    table(["Policy", "Tiny", "Shared"], [(name, *vals) for name, vals in queries.items()])
    print("\nFull controls below use the ordinary hash directory. Peak refers to charged bytes,")
    print("Jobs counts scheduled columns, Concurrent is the highest outstanding count and")
    print("Extra is the additional scheduler payload. Lists, Passes and Moves describe only")
    print("the intrusive ordering work, including extraction of lists already in order.\n")
    table(
        "Shape n Sweep Plan Events Visits Peak Jobs Concurrent Extra Lists Passes Moves".split(),
        costs(cases),
    )
    print("\n## Pressure\n")
    print("Each budget is an observed peak or its immediate predecessor, deduplicated")
    print("within a family and directory. Unpublished counts remain excluded.\n")
    table("Directory Plan Attempts Refusals Interrupted-events".split(), summaries(cases))
    print("\n## Compact graph\n")
    print("Only a matching integer and RDF datatype count as a successful call.\n")
    table(
        "Scope Plan OK Attempts Memory Timeouts".split(),
        [
            (scope, p, *completion([r for r in d["rows"] if r["plan"] == p]))
            for scope, d in panels.items()
            for p in study.ARMS
        ],
    )
    print("\nThe following comparisons use the first embedded attempt on matched active")
    print("labels. Visits are Mixed and Thread, with Park matching Thread. Lower and Higher")
    print("compare charged peaks with Park. Above-M compares Thread with Mixed.")
    print("Active means the short-key path ran. Lists, Passes and Moves count directory work.\n")
    table(
        "Scope Axis Matched Events Mixed Thread Lower Higher Above-M Active Jobs Lists Passes Moves".split(),
        (r for scope, d in panels.items() for r in aggregate(scope, d)),
    )
    print("\nThe next table covers every matched 128 MiB degree label and each class with")
    print("at least one job. Charged peaks and scheduler payloads are in bytes.\n")
    table(
        "Scope Label Axis Mixed Thread Mixed-B Park-B Thread-B Heap Extra Jobs Moves".split(),
        (r for scope in ("classes", 128) for r in examples(scope, panels[scope])),
    )
    print("\n### Worker measurements\n")
    print("RSS and charge are distinct high-water marks in bytes. Rate counts verified")
    print("answers per total wall second. Native request quantiles in milliseconds are")
    print("nearest-rank over matched successful attempts. Filesystem caches were shared.\n")
    print(
        "Class workers have no separate RSS sample. Degree labels identify the memory limit in MiB.\n"
    )
    table(
        "Panel MiB Mode Axis Plan OK Attempts Memory Timeouts RSS Charge Matched Rate p50 p95 p99".split(),
        ((scope, *r) for scope, records in panels.items() for r in profile(records, study.ARMS)),
    )
    repeat_table(panels, study.ARMS)
    print("\n## Paired budgets\n")
    print("Each entry gives status / charged peak / paid events / settled visits.")
    print("A stop discards every partial credit.\n")
    table(["Directory", "Family", "Limit", *units.PLANS], pressure(cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    render(parser.parse_args().root)
