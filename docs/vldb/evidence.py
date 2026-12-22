"""Check the manuscript's quantitative tables against archived study summaries.

Run python3 -B -m docs.vldb.evidence at the repository root. This checks
transcription, populations and arithmetic. Each study's own replay checks
the summaries against its raw observations.
"""

from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import geometric_mean, median

from . import delivery, pareto, quantile_bounds, quantile_joint, rescore, rescore_full, scale_table
from .example import cache_plot


HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE.parents[1] / "bench/results" / name).read_text(encoding="utf-8"))


def require(condition, evidence):
    if not condition:
        raise ValueError(f"unexpected evidence in {evidence}")


def dispatch(joint):
    """The joint study recorded untimed diagnostic events separately per layout."""
    compressed = (HERE.parents[1] / "bench/results/vldb-packed-campaigns/joint.json.gz").read_bytes()
    require(sha256(compressed).hexdigest() == joint["sha256"], "joint trace digest")
    panels = json.loads(gzip.decompress(compressed))["panels"]
    layouts = {key for key in panels if key.endswith("-core")}
    require(len(layouts) == 6, "physical diagnostics")
    for layout in layouts:
        traces = panels[layout]["diagnostics"]["adaptive-full"]
        names = panels[layout]["query_sha256"]
        require(len(names) == 19 and traces.keys() == {"pools", *names}, "diagnostic population")
        require([q for q in names if not traces[q]] == ["15-tiny"], "inactive packed tail")
        tally = Counter(event.split(" shape=")[0] for q in names for event in traces[q])
        require(tally == {"packed_tail action=build": 11, "packed_tail action=hit": 103},
                "tail action totals")

def projections():
    """Compare every certified meeting minimum, joining duplicate rows only on exact agreement."""
    from .role_native import matrices
    from .role_prices import archive

    panels = {}
    for yago in (True, False):
        for joint in (False, True):
            # Also verifies feasible prefixes and the lower-bound packing.
            path = archive(yago, joint).with_name("joint-prices.json" if joint else "prices.json")
            tables = json.loads(path.read_bytes())["graphs"]
            for key, _, _, _ in matrices(yago, joint):
                modes = tables[key]["modes"]

                def numbers(arm):
                    row = modes[arm]["literal"]
                    return [row["optimum"], row["paired"]]

                panel = panels.setdefault(key, {})
                require(panel.setdefault("raw", numbers("Raw")) == numbers("Raw"), key)
                panel["joint" if joint else "role"] = numbers("Marks")
    require(len(panels) == 13, "complete role panels")
    for field, strict in enumerate((9, 8)):
        better = sum(p["role"][field] < p["joint"][field] for p in panels.values())
        worse = sum(p["role"][field] > p["joint"][field] for p in panels.values())
        require((better, worse) == (strict, 0), "refinement comparison")
    for label, keys in [
        ("Skew", ["10m-adaptive"]), ("Citations", ["pilot-citations"]),
        ("GO", ["pilot-ontology"]), ("Type", ["pilot-compact", "pilot-expanded"]),
        ("Label C", ["compact-label"]), ("Label E", ["expanded-label"]),
        ("Subclass", ["compact-subClassOf", "expanded-subClassOf"]),
        ("Location", ["compact-location", "expanded-location"]),
        ("Neighbors", ["compact-neighbors", "expanded-neighbors"]),
    ]:
        first = panels.pop(keys[0])
        for k in keys[1:]:
            require(panels.pop(k) == first, "graphs differ on " + label)
        yield [label, *map(str, first["raw"] + first["joint"] + first["role"])]
    require(not panels, "unreported roles")


def packed():
    joint = read("vldb-packed-campaigns/report.json")["joint"]
    dispatch(joint)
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
            if label == "control":
                cohort = arm["subsets"]["active"]
                typed, wall = cohort["typed_clock"], cohort["attempt_wall"]
                shares = (typed["sum_ns"] / clock["sum_ns"],
                          wall["sum_ns"] / (arm["elapsed_s"] * 1e9))
                target = ["13.90%", "3.80%"] if api == "ids" else ["13.12%", "1.92%"]
                require((typed["n"], wall["n"]) == (9, 10) and
                        [f"{f:.2%}" for f in shares] == target, "active time denominators")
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


def layouts():
    """Check the common 106-request positive packet on the expanded YAGO view."""
    data = read("unified-yago/report.json")["expanded"]
    base = data["base"]
    rows = base["rows"]
    extra = base["dictionary_bytes"] + base["manifest_bytes"]
    require((rows, extra, data["proofs"]) == (1001790, 10430967, 5300), "coded input")
    counts = {"aggregate": 17, "intersect": 36, "intersect_count": 36, "join": 17}
    for arm, label in (("A", "A four"), ("B", "B six"), ("C", "C shared"),
                       ("D", "D succinct"), ("E", "E strips"), ("F", "F stars"),
                       ("one", "Plain one"), ("six", "Plain six")):
        runs = [row for row in data["matrix"] if row["arm"] == arm]
        require([r["start"] for r in runs] == [0, 1], arm)
        stats = data["summaries"][arm]
        parts = runs[0]["parts"]
        decoded = runs[0]["overall"]["decoded"]
        for run in runs:
            require(run["parts"] == parts and run["image"] == runs[0]["image"], arm)
            require(sum(parts.values()) == stats["index"] == run["index_bytes"], arm)
            require(stats["index"] + extra == run["total_bytes"] == stats["total"], arm)
            ops = run["operators"]
            require({k: v["requests"] for k, v in ops.items()} == counts, arm)
            for field, expected in (("requests", 106), ("rows", 277), ("decoded", decoded)):
                require(run["overall"][field] == sum(v[field] for v in ops.values()) == expected,
                        (arm, field))
        peak = max(r["build_rss"] for r in runs)
        require(peak == stats["build_rss"], arm)
        yield [label, f"{stats['index']/1e6:.2f}", f"{parts['navigation']/1e6:.2f}",
               f"{stats['total']/rows:.2f}", f"{peak/2**20:.1f}", f"{decoded:,}"]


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
    """Require the same named rows, in the same order, in all quantitative tables."""
    independent_bags()
    text = (HERE / "paper.md").read_text(encoding="utf-8")
    for number, source in ((3, pareto), (4, cache_plot), (5, delivery)):
        _, caption, tail = text.partition(f"**Figure {number}.")
        require(caption and caption not in tail, f"figure {number} caption")
        points = tail.split("\n\n", 2)[1].splitlines()[2:]
        require(points == ["| " + " | ".join(row) + " |" for row in source.description()],
                f"Figure {number} or archived samples changed")
        print(f"Figure {number} matches {len(points)} rows from {source.__name__}")
    joint = (HERE / "quantile-joint.md").read_text(encoding="utf-8")
    endpoints = [line for line in joint.splitlines() if line.startswith(("| IDs |", "| HTTP |"))]
    require(len(endpoints) == 24 and endpoints == list(quantile_joint.table(extended=True)),
            "joint outside clock bounds")
    note = (HERE / "attribution.md").read_text(encoding="utf-8")
    require("\n".join("| " + " | ".join(row) + " |" for row in quantile_bounds.rows()) in note,
            "outside clock bounds")
    require("\n".join("| " + " | ".join(row) + " |" for row in peers()) in note,
            "historical controls")
    require("\n".join("| " + " | ".join(row) + " |" for row in layouts()) in note,
            "expanded YAGO controls")
    tables = (pareto.table, packed, labels, outcomes, clocks, traversals, scale_table.table, projections)
    for number, source in enumerate(tables, 1):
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
