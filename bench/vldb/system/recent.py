"""Build ledger rows from the path and Q4 replays and the verified WDBench contrasts."""
import csv
import json
from statistics import median
import subprocess
import sys

# Keep external release identities separate from the packet they authorize.
ORDERED = ("--sha256", "a8da56c52ad7199df5040b1667012ff544a298a0ccf67b33e4b47dcb50022755",
           "--policy-sha256", "e926e3db12c7b197b317f29d22d86f29e71b26bc768f339cff4a93f63eab53de",
           "--release-sha256", "84798f6c9cc4b99d2b1f5168fd06e738815ce1616bcfb10fe9407ee27839b104")
GROUPS = ("ordinary/role", "ordinary/joint", "supplemental/role", "supplemental/joint")


def _replay(path, *args):
    # Independent interpreters prevent collisions between identically named helpers.
    return subprocess.check_output([sys.executable, "-E", "-s", "-B", path, *args])


def _ratio(group, pair, blocks, metric="count_ns"):
    timers = group[metric]
    left, right = (timers[k]["blocks"] for k in pair.split("/"))
    if len(left) != blocks or len(right) != blocks or min(left) <= 0 or min(right) <= 0:
        raise ValueError("incomplete positive clocks")
    ratios = [x / y for x, y in zip(left, right, strict=True)]
    return f"{median(ratios):.4f} ({sum(v > 1 for v in ratios)}/{blocks})"


def _products(results):
    clock = json.loads(_replay(results / "role-clock-01/replay.py", "--json"))
    for name, blocks in (("guard", 6), ("stream", 10)):
        trial = clock[name]
        calibration = 55 * len(trial["arms"])
        if (trial["calibration"], trial["scored"]) != (calibration, calibration * blocks):
            raise ValueError("path denominator")
        groups = trial["groups"]
        if [len(groups[k]["panels"]) for k in GROUPS] != [13, 13, 10, 10]:
            raise ValueError("path panels")
        yield name, "role-clock-01", blocks, [groups[k]["metrics"] for k in GROUPS]

    for name in ("memo", "gap", "first", "cover", "links", "pages"):
        if name in ("cover", "links", "pages"):
            folder, script = f"role-first-01/{name}", f"{name}_replay.py"
        else:
            folder, script = f"role-{name}-01", "replay.py"
        report = json.loads(_replay(results / folder / script, "--json"))
        groups = [report[k] for k in GROUPS]
        if any(g["excluded"] for g in groups) or [len(g["included"]) for g in groups] != [13, 13, 10, 10]:
            raise ValueError("incomplete products")
        yield name, folder, 10, groups


def paths(results, table):
    yield "## Positive-path count replays"
    yield ""
    yield ("Each trial used 55 weighted products. The two layouts each had 13 ordinary "
           "and ten supplemental products. Five alias and four hub controls used role only "
           "and stay outside those pools. Guard completed 165 calibration and 990 scored calls. "
           "Pages completed 550 and 5,500. Each of the six other runs completed 275 and 2,750.")
    yield ""
    yield ("Separate pilots contributed no timings. Memo passed 30 calls, pages passed 80 "
           "and gap, cover and links each passed 40. First rejected all 40 requests for "
           "reuse without pending support and passed all 40 corrected requests.")
    yield ""
    yield ("Each timing cell gives the median ratio of summed times within matched blocks. "
           "Above one favors the denominator. Parentheses count its strict wins. Count "
           "excludes image opening, reader preparation, parsing and factor generation. "
           "Arm names are local to each linked study.")
    yield ""
    pairs = {"guard": ("R/G",), "stream": ("G/SG",), "memo": ("SG/S",), "gap": ("SG/GX",),
             "first": ("GX/FX", "IX/FX"), "cover": ("FX/CX",), "links": ("FX/local", "local/both"),
             "pages": ("local/fill", "pin/fill", "replace/fill")}
    rows = []
    for run, folder, blocks, groups in _products(results):
        link = f"[{run}](../../bench/results/{folder}/README.md)"
        for pair in pairs[run]:
            rows.append([link, pair, "count", *(_ratio(g, pair, blocks) for g in groups)])
            if run == "stream":
                rows.append([link, pair, "prepare + count",
                             *(_ratio(g, pair, blocks, "prepared_ns") for g in groups)])
    yield from table("Run/Pair/Scope/Ordinary role/Ordinary joint/Supplemental role/Supplemental joint", rows)
    yield ("The table retains every scored block. The [page sensitivity checks]"
           "(../../bench/results/role-first-01/pages/README.md#sensitivity-and-individual-losses) "
           "show how excluding citations reverses the ordinary local/fill result. The products "
           "informed tuning. Replay trusts the registered images and worker identities.")
    yield ""


def _rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def _ordered_cells(rows):
    settings = {"paired": ("off", "mirror", 16), "cost": ("replay", "mirror", 40),
                "scalar": ("off", "sparse", 16), "peer": ("oxigraph", "mirror", 16)}
    index = {(r["study"], r["scale"], r["mode"], r["sweep"], r["base"], r["arm"]): r for r in rows}
    if len(index) != len(rows) or len(rows) != 348:
        raise ValueError("paired roster")
    for study, (base, arm, n) in settings.items():
        for scale in ("100000", "1000000"):
            for mode in (("http",) if study == "peer" else ("ids", "owned", "http")):
                cells = []
                for sweep in ("first", "repeat"):
                    r = index[study, scale, mode, sweep, base, arm]
                    if int(r["shared"]) != n or int(r["assigned"]) != n:
                        raise ValueError("ordered denominator")
                    cells.append(f'{float(r["median"]):.3f} ({r["slower"]}/{n})')
                yield [study, scale, mode, f"{base}/{arm}", *cells]


def ordered(results, table):
    folder = results.parent / "vldb/sp2/ordered"
    data = folder / "full01"
    _replay(folder / "replay.py", data, *ORDERED)
    service = _rows(data / "service.tsv")
    process = _rows(data / "process.tsv")
    for name, runs, slots in (("paired", 96, 768), ("cost", 300, 2400),
                              ("scalar", 96, 768), ("peer", 32, 256)):
        calls = [r for r in service if r["study"] == name]
        if (sum(int(r["processes"]) for r in process if r["study"] == name) != runs
                or any(sum(int(r[k]) for r in calls) != slots for k in ("issued", "ok"))):
            raise ValueError("ordered coverage")
    yield "## Ordered counts derived from Q4"
    yield ""
    yield ("The [ordered SP²Bench replay](../../bench/vldb/sp2/ordered/README.md) links all 4,192 "
           "slots to typed summaries. Process and slot counts are paired 96/768, cost 300/2,400, "
           "scalar 96/768 and peer 32/256. No missing calls or errors were recorded. These "
           "generator targets and query variants form a separate cohort from earlier SP²Bench "
           "controls. Only the HTTP peer run compares engines, with different stores and caches.")
    yield ""
    yield ("Cells give the median of matched block service ratios and the number of slower "
           "denominator calls over all paired slots. Above one favors the denominator. Cost uses "
           "ten blocks and each other study uses four. The first sweep may inherit caches. "
           "Repeat shares its process. Scalar uses bag and key queries. Public records cannot "
           "regrade the original bodies, verify graph equality or prove strategy activation. "
           "The [chart](../../bench/vldb/sp2/ordered/comparison.svg) uses ratios of sweep totals. "
           "These measurements predate the spill and empty-prefix checks.")
    yield ""
    yield from table("Study/Target/API/Pair/First/Repeat", _ordered_cells(_rows(data / "paired.tsv")))


def _direction_rows(records):
    for mode, label in (("ids", "Rust IDs"), ("http", "HTTP")):
        baseline = f"baseline-{mode}"
        runs = [v for k, v in records.items() if k.endswith("-" + mode)]
        if len(runs) != 7 or any(
            (sum(r["outcomes"].values()), r["outcomes"]["verified_match"],
             r["outcomes"]["no_reference"]) != (2658, 1236, 16) for r in runs
        ):
            raise ValueError("direction coverage")
        deltas = [v["contrast"] for k, v in records.items() if k.endswith("-" + mode) and k != baseline]
        if len(deltas) != 6 or any(d["four_ns"] + d["rest_ns"] != d["total_ns"] for d in deltas):
            raise ValueError("direction split")
        row = [label]
        for key in ("four_ns", "rest_ns", "total_ns"):
            values = [d[key] / 1e9 for d in deltas]
            row.append(f"{min(values):+.3f} to {max(values):+.3f}")
        losses = [len(d["regressions"]) for d in deltas]
        yield [*row, f"{min(losses)} to {max(losses)}"]


def directions(results, table, read):
    # The renderer checks the pinned cases, summary, metrics and diagram.
    _replay(results / "wd-directions-01/render.py")
    records = read("wd-directions-01/contrast.json")
    yield "## WDBench direction policies"
    yield ""
    yield ("The [seven-policy study](../../bench/results/wd-directions-01/README.md) "
           "attempted 37,212 requests. Each of 14 passes had the same 1,236 primary matches "
           "and 16 supplementary matches. The [outcome table](../../bench/results/wd-directions-01/tables.md) "
           "retains all 1,406 incomplete or unsupported assignments per pass.")
    yield ""
    yield ("Ranges span the six alternatives minus the baseline within each interface. "
           "Negative seconds indicate savings. Different settings can supply the extremes in each column. "
           "The last column counts individual requests over 1.5 times baseline. The four "
           "queries came from an earlier study. Only the primary matches enter these comparisons.")
    yield ""
    yield from table("API/Earlier four (s)/Other 1,232 (s)/All 1,236 (s)/Over 1.5×", _direction_rows(records))
    yield ("Each setting ran once per interface, without a dispatch trace. "
           "The ledger checks the published summaries and [figure](../experimental-evidence.md#seven-direction-policies). "
           "Use the [full replay](../../bench/results/wd-directions-01/replay.md) to check individual archives.")
    yield ""


def _saturation_rows(summary):
    selected = [r for r in summary if (r["control"], r["candidate"]) == ("4", "5")]
    index = {(r["mode"], r["cache"]): r for r in selected}
    modes = {"ids": "Embedded Rust IDs", "http": "HTTP"}
    starts = {"cold": "after eviction", "repeat": "on repeat"}
    if len(selected) != 4 or set(index) != {(m, s) for m in modes for s in starts}:
        raise ValueError("saturation coverage")
    for mode, api in modes.items():
        for start, phase in starts.items():
            row = index[mode, start]
            yield [f"{api} {phase}", row["geomean"], row["drop_143"], f'{row["wins"]}/8']


def saturation(results, table, read):
    root = results / "wd-saturation-01"
    order = read("wd-saturation-01/replay/order.json")
    if order["primary"] != [4, 5] or len(order["block"]) != 8 or order["timing_slots"] != 2560:
        raise ValueError("saturation registration")
    tables = root / "analysis/tables"
    _replay(root / "analysis/derive.py", root / "replay/data/sessions.jsonl", tables, "--check")
    _replay(root / "answers/check.py")
    yield "## Does saturation change measured response time?"
    yield ""
    yield ("[Eight policies](../../bench/results/wd-saturation-01/README.md) ran on ten path queries. "
           "All 2,560 calls matched their registered references. "
           "Arm 4 used cumulative reserve. Arm 5 saturated each posting at the same copy bound. "
           "We divide arm 4's sum by arm 5's sum per block and take the geometric mean over "
           "eight blocks. Above one favors arm 5.")
    yield ""
    yield from table("Interface and start/All ten/Omit query 143/Blocks won by arm 5 on all ten",
                     _saturation_rows(_rows(tables / "summary.tsv")))
    yield ("The omission is a sensitivity check. Each session started a fresh process. "
           "Later calls in an evicted session could reuse pages. "
           "The [analysis](../../bench/results/wd-saturation-01/analysis/README.md) includes "
           "throughput, tails, memory and 4,480 comparisons. "
           "A [separate Jena pass](../../bench/results/wd-saturation-01/answers/README.md) "
           "confirmed all ten reference bags. The policies remain experimental.")
    yield ""


def _merge_sip_rows(rows):
    index = {(r["panel"], r["layout"], r["api"], r["pass"], r["arm"]): int(r["total_ns"])
             for r in rows}
    panels = ("original", "repeat")
    layouts = ("skew", "dense", "mixture")
    variants = [("ids", "first"), ("ids", "repeat"), ("http", "first"), ("http", "repeat")]
    expected = {(p, layout, api, phase, arm)
                for p in panels for layout in layouts for api, phase in variants
                for arm in ("main", "off", "fence")}
    if (set(index) != expected or len(index) != len(rows)
            or min(index.values()) <= 0 or any(r["n"] != "24" for r in rows)):
        raise ValueError("merge filter coverage")
    for panel, title in zip(panels, ("Original", "Rerun"), strict=True):
        for layout in layouts:
            results = [title, layout]
            for api, phase in variants:
                off = index[panel, layout, api, phase, "off"]
                fence = index[panel, layout, api, phase, "fence"]
                results.append(f"{off / fence:.4f}")
            yield results


def merge_sip(results, table, read):
    root = results / "merge-sip-01"
    for prefix in ("", "repeat-"):
        read(f"merge-sip-01/{prefix}ledger.json")
    _replay(root / "compare.py", "--check")
    yield "## Skipping PSO blocks during a merge join"
    yield ""
    yield ("[Two synthetic acquisitions](../../bench/results/merge-sip-01/README.md) "
           "each verified 864 calls. Each ratio divides the sum of 24 off times "
           "by the sum with fence filtering requested in the same binary. "
           "Above one favors filtering. First follows worker startup without eviction. "
           "Repeat uses the same worker and rotation.")
    yield ""
    yield from table("Acquisition/Layout/Rust ID first/Rust ID repeat/HTTP first/HTTP repeat",
                     _merge_sip_rows(_rows(root / "calls.tsv")))
    yield ("The skewed layout improved in both acquisitions. Its repeat HTTP maximum "
           "rose both times. Repeat time on dense data increased on both interfaces. "
           "Separate EXPLAIN calls reported skipped blocks only on skew. "
           "The [request tails](../../bench/results/merge-sip-01/calls.tsv) and "
           "[worker costs](../../bench/results/merge-sip-01/workers.tsv) use different clocks.")
    yield ""


def _crj_sweeps(report):
    expected = {"match": 1236, "unverified": 16, "incomplete": 1406}
    if (report["replay"]["assigned"] != {"full": 15948, "gate": 180, "diagnostic": 492}
            or len(report["cases"]["six"]) != expected["match"]):
        raise ValueError("incomplete WDBench experiment")
    for api, label in (("ids", "Rust IDs"), ("http", "HTTP")):
        pair = report["modes"][api]["same_trial"]
        if (pair["A"], pair["B"]) != ("N", "S"):
            raise ValueError("WDBench policy labels")
        for key in ("all", "without_four"):
            panel = pair["panels"][key]
            stats = panel["common"]
            n = 1236 if key == "all" else 1232
            if (stats["a"]["n"] != n or stats["b"]["n"] != n
                    or panel["assigned"] != n + 1422):
                raise ValueError("WDBench comparison coverage")
            left, right = stats["sum_ratio_a_b"]
            yield [label, n, f"{left/1e9:.3f}", f"{right/1e9:.3f}", f"{left/right:.5f}",
                   len(panel["improvements"]), len(panel["regressions"])]
        for arm in ("M", "N", "S"):
            session = report["replay"]["sessions"][f"full-{arm}-{api}"]
            if session["grades"] != expected or session["verified_rows"] != 9338171:
                raise ValueError("WDBench full sweep grades")


def crj_sweeps(results, table, read):
    folder = "wd-linux-crj-01"
    packet = read(f"{folder}/sweeps.json.gz")
    supplement = read(f"{folder}/secondary/secondary.json")
    report = json.loads(_replay(results / folder / "replay.py"))
    if (packet["registration"] != report["protocol"] or packet["index"] != report["index"]
            or supplement["comparisons"] != 96 or supplement["conflicts"] != 0
            or supplement["included_in_performance"]):
        raise ValueError("full CRJ evidence")
    yield "## Saturated CRJ across all WDBench queries"
    yield ""
    yield ("[Six full sweeps](../../bench/results/wd-linux-crj-01/README.md) attempted "
           "2,658 queries each. N and S use the same binary. S opts into CRJ with "
           "saturated meeting. Times sum verified native clocks in seconds. "
           "The second row per interface removes four historical cases. "
           "Large wins and losses use a strict 1.5× threshold.")
    yield ""
    yield from table("Interface/Matches/N seconds/S seconds/N divided by S/Large wins/Large losses",
                     _crj_sweeps(report))
    yield ("Every sweep had 1,406 incomplete requests. The 16 additional answers with "
           "secondary checks stay outside the timings. Matched p95 increased on both interfaces. "
           "See [service cost](../../bench/results/wd-linux-crj-01/SERVICE.md) for driver time, "
           "restarts and timeout transitions.")
    yield ""
