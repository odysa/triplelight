"""Check the manuscript's quantitative tables against archived study summaries.

Run python3 -B -m docs.vldb.evidence at the repository root. This checks
transcription, populations and arithmetic. Each study's own replay checks
the summaries against its raw observations.
"""

import json
from pathlib import Path
from statistics import geometric_mean, median

from . import rescore, rescore_full


HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE.parents[1] / "bench/results" / name).read_text(encoding="utf-8"))


def require(condition, evidence):
    if not condition:
        raise ValueError(f"unexpected evidence in {evidence}")


def space():
    reports = read("shared-layout-v2/summary.json")
    require((reports["totals"]["builds"], reports["totals"]["answers"]) == (102, 2856),
            "layout totals")
    labels = {"watdiv": "WatDiv", "bsbm": "BSBM", "lubm": "LUBM"}
    for fixture, display in labels.items():
        report = reports[fixture]
        require(not report["excluded"], fixture)
        for mode, layout in [("adaptive", "Local"), ("combined", "Shared"),
                             ("filtered", "Filtered")]:
            build = report["builds"][mode]
            require(build["builds"] == 2, (fixture, mode))
            times = []
            for cache, calls in [("cold", 2), ("warm", 10)]:
                panel = report["http_" + cache][mode]
                require(panel["outcomes"] == {"ok": calls * len(report["common"])},
                        (fixture, mode, cache))
                times.append(f"{sum(panel['query_ms'].values()):,.1f}")
            yield [display + "-like", layout, f"{build['bytes_per_triple']:.3f}",
                   f"{build['triples_per_s'] / 1e6:.3f}",
                   f"{build['peak_temporary_bytes'] / build['store_bytes']:.2f}", *times]


def packed():
    joint = read("vldb-packed-campaigns/report.json")["joint"]
    panels = [
        ("Control", "v5", "main"),
        ("V5, joins off", "v5", "off"),
        ("V5, full", "v5", "adaptive-full"),
        ("Shared, full", "shared", "adaptive-full"),
        ("Gap, full", "gap", "adaptive-full"),
        ("Combined, full", "both", "adaptive-full"),
    ]
    expected = joint["panels"]["v5-core"]["modes"]["http"]["main"]["ms"].keys()
    require(len(expected) == 19, "joint query population")
    for label, store, policy in panels:
        row = [label, f"{joint['stores'][store]['bytes_per_triple']:.3f}"]
        for api in ("http", "owned", "ids"):
            arm = joint["panels"][store + "-core"]["modes"][api][policy]
            require(arm["calls"] == 266 and arm["ms"].keys() == expected, (store, policy, api))
            row.append(f"{sum(arm['ms'].values()):.3f}")
        yield row


def labels():
    reports = read("crj-products-v2/effects.json")
    schedules = read("crj-products-v2/summary.json")
    for api, report in reports.items():
        panel = schedules[f"labels-{api}-timed"]
        require(len(report["common"]) == 6 and panel["common"] == report["common"], api)
        require(set(report["failures"]) == {"decoy-2048", "decoy-4096"}, api)
        for policy, arm in panel["arms"].items():
            expected = ({"ok": 288} if policy.startswith("two") else
                        {"ok": 216, "timeout": 36, "memory_limit": 36})
            require(arm["status"] == expected, (api, policy))
    for label, change in [
        ("Add second label, ordinary pivots", "second_label"),
        ("Add second label, matched pivots", "second_label_after_matching"),
        ("Add matching, one label", "match_one_label"),
        ("Add matching, two labels", "match_two_labels"),
    ]:
        row = [label]
        for api in ("ids", "http"):
            by_query = reports[api]["effects"][change]["by_query"]
            require(set(by_query) == set(reports[api]["common"]), change)
            require(all(len(values) == 3 for values in by_query.values()), change)
            blocks = zip(*by_query.values())
            row.append(", ".join(f"{geometric_mean(block):.2f}" for block in blocks))
        yield row


def census():
    report = read("crj-corpus/summary.json")
    require(not any(report["conflicts"].values()), "census answer conflicts")
    for api, display in (("ids", "IDs"), ("http", "HTTP")):
        for build, revision, policy, label in [
            ("crjmain", "8627e703", "base", "control"),
            ("crj1", "83c9f768", "meeting", "meeting"),
        ]:
            require(report["builds"][build]["source"].startswith(revision), build)
            name = f"full-{build}-{api}-{policy}"
            require(name not in report["pending"], name)
            arm = report["full"][name]
            require(arm["resources"]["oom_kill"] == 0, name)
            all_cases = arm["all"]
            clock = all_cases["typed_clock"]
            require(all_cases["selected"] == sum(all_cases["statuses"].values()) == 2658, label)
            require(clock["n"] == all_cases["complete"] == all_cases["statuses"]["ok"], label)
            require((clock["n"], all_cases["rows"], all_cases["empty"]) == (1211, 8880047, 110),
                    label)
            for gate, matches in [("gate_jena", 13), ("link_hdt", 9)]:
                counts = arm["references"][gate]["counts"]
                require(counts["match"] == matches and counts["mismatch"] == 0, gate)
            yield display + " " + label, arm, name


def independent_bags():
    """Compare Table 4 with timed attempts and the disjoint answer sources."""
    results = rescore.RESULTS
    replay = rescore_full.report(results / "crj-corpus", False,
                                 results / "wdbench-hdt-tail/answers.json")
    keys = set()
    for _, arm, name in census():
        run = replay["logs"][name]
        complete = run["typed"]
        keys.add(complete["cases_sha256"])
        require(run["matched"] == complete and run["attempts"] == 2658, name)
        require(dict(run["incomplete"], ok=complete["queries"]) == arm["all"]["statuses"],
                (name, "outcomes"))
        for quantile in ("p50", "p95", "p99"):
            require(complete["clock_ns"][quantile] == arm["all"]["typed_clock"][quantile + "_ns"],
                    (name, quantile))
        require(run["matched_by_source"] == {
            "jena": {"queries": 1065, "rows": 8201720},
            "earlier_hdt_only": {"queries": 8, "rows": 22073},
            "supplement": {"queries": 138, "rows": 656254},
            "challenge_464": {"queries": 0, "rows": 0},
        }, (name, "independent bag coverage"))
        ids = "-ids-" in name
        require(run["challenges"][rescore_full.BLANK] == {
            "status": "oversized_rows" if ids else "oversized_bytes",
            "counted_rows": 1193507 if ids else None,
            "reference_rows": 1193507, "bag": "unchecked",
        }, (name, "single blank"))
    require(len(keys) == 1, "same completed cases across Table 4")


def outcomes():
    keys = ("ok", "memory_limit", "oversized_bytes", "oversized_rows", "unsupported_bnode",
            "timeout")
    for label, arm, _ in census():
        yield [label, *(f"{arm['all']['statuses'][key]:,}" for key in keys)]


def clocks():
    for label, arm, _ in census():
        clock = arm["all"]["typed_clock"]
        quantiles = [f"{clock[key] / 1e6:,.3f}" for key in ("p50_ns", "p95_ns", "p99_ns")]
        yield [label, *quantiles, f"{clock['n'] / arm['elapsed_s']:.3f}"]


def traversals():
    campaigns = read("crj-corpus/cohorts/summary.json")["campaigns"]
    prefixes = read("crj-prefixes/report.json")
    require((prefixes["attempts"], prefixes["certified"]) == (22, 20), "trace coverage")
    for policy, label in [
        ("forward", "Forward"), ("reverse", "Reverse"), ("heuristic", "Degree"),
        ("independent", "Independent paired"), ("paired", "Shared paired"),
        ("meeting", "Shared meeting"),
    ]:
        arm = campaigns["audit-crjmain-crj1-ids"]["arms"][policy]
        work = arm["work"]
        require(work["batches"] == 10 and not work["fallback"], policy)
        require((work["rows"], work["pairs"]) == (27227058, 416443), policy)
        require(work["seeks"] == work["events"], policy)
        require(work["counts"] == (41740 if policy == "heuristic" else 0), policy)
        http = campaigns["audit-crjmain-crj1-http"]["arms"][policy]["work"]["by_query"]
        require(work["by_query"].keys() == http.keys(), policy)
        for query, item in work["by_query"].items():
            for metric in ("events", "edges", "rounds", "seeks", "counts"):
                require(item[metric] == http[query][metric], (policy, query, metric))
        if policy in prefixes["policies"]:
            trace = prefixes["policies"][policy]
            require(work["events"] == trace["work"], policy)
            require(work["oracle"]["complete"] and work["oracle"]["total_opt"] == trace["opt"],
                    policy)
        common = work["events"] - work["by_query"]["c2rpqs/143"]["events"]
        require(common == arm["common_work"]["events"], policy)
        yield [label, f"{work['events']:,}", f"{work['edges']:,}", f"{common:,}",
               f"{work['scheduler_ns'] / 1e6:,.2f}"]


def peers():
    for label, peer, api in [
        ("Oxigraph 0.5.14 HTTP", "oxigraph", "http"),
        ("Fuseki 6.4.0 HTTP", "fuseki", "http"),
        ("QLever `173d20c` HTTP", "qlever", "http"),
        ("Oxigraph 0.5.14 owned", "oxigraph", "owned"),
    ]:
        row = [label]
        for fixture, size in [("bsbm-pc28500", 20), ("lubm100", 14), ("watdiv-sf100", 20)]:
            name = f"{fixture}-{peer}-{api}"
            withheld = name == "bsbm-pc28500-qlever-http"
            folder = name + "-meta" if withheld else name
            arm = read(f"vldb-wave50/{folder}/summary.json")
            require(arm["controlled"] and arm["referenced"] and arm["peer"] == peer, name)
            if withheld:
                failures = arm["failures"]
                require(not arm["complete"] and len(failures) == 156, name)
                require({case["error"] for case in failures} == {"answer_mismatch"}, name)
                require(len({case["name"] for case in failures}) == 13, name)
                row.append("Withheld")
            else:
                require(arm["complete"] and not arm["failures"], name)
                require(arm["all_labels"]["requests"] == size, name)
                samples = arm["all_labels"]["geomean_ratio"]["samples"]
                require(len(samples) == 6, name)
                row.append(f"{median(samples):.3f}")
        yield row


def check():
    """Require the same named rows, in the same order, in all seven tables."""
    independent_bags()
    text = (HERE / "paper.md").read_text(encoding="utf-8")
    for number, source in enumerate((space, packed, labels, outcomes, clocks, traversals, peers), 1):
        _, caption, tail = text.partition(f"**Table {number}.")
        require(caption and caption not in tail, f"table {number} caption")
        table = tail.split("\n\n", 2)[1].splitlines()
        expected = ["| " + " | ".join(row) + " |" for row in source()]
        if table[2:] != expected:
            raise ValueError(f"Table {number} differs from archived summaries. Expected rows\n"
                             + "\n".join(expected))
        print(f"Table {number} matches {len(expected)} rows from {source.__name__}")


if __name__ == "__main__":
    check()
