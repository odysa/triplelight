"""Recalculate effects from paired integer totals with a candidate-time convention."""

from collections import Counter
from decimal import Decimal, localcontext
from math import prod, isclose

from pack import require

PRIMARY = ("N/E", "N/J", "N/M", "J/E", "M/E")
TERMS = {"prefix": ("JN", "EM", 2), "exhaustion": ("MN", "EJ", 2), "interaction": ("EN", "JM", 1)}
MEASURES = (*PRIMARY, *TERMS)
PASSES = ("ids_first", "ids_repeat", "http_first", "http_repeat")
PROFILES = ("nested", "ordinary")
MARKERS = ("arms candidates rows active_peak depth_peak bucket_peak stack_full domain_complete "
           "count_seeks fill_seeks edge_seeks order_seeks id_bytes id_peak_bytes fresh_bytes "
           "stack_bytes scc_bytes output_bytes component_peak_bytes").split()


def tsv(header, rows):
    lines = ["\t".join(header.split())]
    for row in rows:
        text = "\t".join("-" if x is None else str(x) for x in row)
        require("\n" not in text and text.count("\t") == lines[0].count("\t"), "table row")
        lines.append(text)
    return ("\n".join(lines) + "\n").encode()


def effects(window):
    for key, observed in window["ratio"].items():
        a, b = key.split("_over_")
        yield b + "/" + a, b, a, 1, observed
    for name, (top, bottom, scale) in TERMS.items():
        yield name, top, bottom, scale, window["factorial"]["mask" if name == "exhaustion" else name]


def ratio(a, b, power):
    with localcontext() as ctx:
        ctx.prec = 44
        return (Decimal(a) / Decimal(b)) ** (Decimal(1) / power)


def band(a, b, power):
    scaled = a * 100**power
    return -1 if scaled < b * 98**power else int(scaled > b * 102**power)


def estimate(clock, top, bottom, scale, registered, sensitivity):
    totals = clock["block_totals_ns"]
    n = len(totals["E"])
    require(n in (10, 12), "design")
    parts = {}
    for term in (top, bottom):
        blocks = [prod(totals[arm][i] for arm in term) for i in range(n)]
        require(min(blocks) > 0, "empty block")
        parts[term] = blocks
    a, b = parts[top], parts[bottom]
    high, low, power = prod(a), prod(b), n * scale
    r = ratio(high, low, power)
    losses = sum(x > y for x, y in zip(a, b, strict=True))
    require(isclose(float(1 / r), registered["gm"], rel_tol=8e-15)
            and losses == registered["losses"], "reciprocal or blocks")
    result = dict(r=r, delta=100 * (r - 1), loss=int(high > low), slower=losses,
                  band=band(high, low, power), blocks=n)
    if sensitivity:
        # Omit complete adjacent mirror pairs. The extrema of ratios survive taking positive roots.
        removed = [(high // (a[i] * a[i + 1]), low // (b[i] * b[i + 1])) for i in range(0, n, 2)]
        ordered = sorted(removed, key=lambda x: Decimal(x[0]) / Decimal(x[1]))
        ends = [ratio(*pair, power - 2 * scale) for pair in (ordered[0], ordered[-1])]
        require(all(isclose(float(x), 1 / y, rel_tol=8e-15) for x, y in
                    zip(ends, reversed(registered["omit_one_mirror_pair_range"]), strict=True)),
                "mirror deletion")
        result.update(lo=ends[0], hi=ends[1])
    return result


def summarize(report, label, all_rows, case_rows, summary):
    for profile in PROFILES:
        for key in PASSES:
            panel = report["results"][profile]["timing"][key]
            api, phase = key.split("_")
            family = (label, profile, api, phase)
            names = sorted(panel["cases"])
            require(names == sorted(q for x in panel["strata"].values() for q in x["queries"]), "strata")
            per_case = {}
            for case in names:
                clock = panel["cases"][case]["clocks"]["native"]
                for comp, a, b, scale, estimate0 in effects(clock):
                    row = estimate(clock, a, b, scale, estimate0, False)
                    per_case.setdefault(comp, {})[case] = row
                    case_rows.append([*family, comp, case, f"{row['r']:.8f}", f"{row['delta']:+.5f}",
                                      row["loss"], row["slower"], row["blocks"]])
            for group, cell in ({"all": panel["overall"]} | panel["strata"]).items():
                clock = cell["clocks"]["native"]
                items = sorted(cell.get("queries", names))
                for comp, a, b, scale, estimate0 in effects(clock):
                    effect = estimate(clock, a, b, scale, estimate0, True)
                    selected = per_case[comp]
                    worst = max(items, key=lambda q: selected[q]["r"])
                    lost = [q for q in items if selected[q]["loss"]]
                    if group == "all":
                        tag = {"exhaustion": "mask"}.get(comp, comp)
                        if "/" in comp:
                            tag = b + "_over_" + a
                        official = panel["worst_native"][tag]
                        require(official["case"] == worst and
                                sorted(v["case"] for v in official["all_losses"]) == lost, "all losses")
                    effect.update(lost=len(lost), size=len(items), worst=worst, largest=selected[worst]["delta"])
                    summary[label, profile, key, group, comp] = effect
                    all_rows.append([*family, group, comp, f"{effect['r']:.8f}", f"{effect['delta']:+.5f}",
                                     effect["slower"], effect["blocks"], f"{effect['lo']:.8f}",
                                     f"{effect['hi']:.8f}", len(lost), len(items), worst,
                                     f"{effect['largest']:+.5f}", ",".join(lost) or "-"])


def diagnose(report, label, reference):
    """Pair every eligible observation, retaining the incomplete K search and unmarked cases."""
    marks = {}
    for name in ("stress", *PROFILES):
        part = report["results"][name]
        tests = {(r["api"], r["arm"], r["case"]): r for r in part["hypotheses"]}
        for row in part["diagnostic"]:
            api, arm, case = row["api"], row["arm"], row["case"]
            test = tests.pop((api, arm, case))
            event = row["event"] or {}
            require(test["supported"] and test["observed"] == bool(event), "forecast residual")
            if event:
                expected = row["interpretation"]
                require(expected["matches_model"] and all(expected["prediction"][k] == event[k]
                        for k in expected["observed_minus_predicted"]), "numeric forecast")
            key = (name, arm, case)
            datum = [row["status"], row["verdict"], event.get("status"), int(test["direct"]),
                     *[event.get(field) for field in MARKERS]]
            require(marks.setdefault(key, datum) == datum, "API diagnostic mismatch")
        require(not tests, "unobserved diagnostic")
    require(len(marks) == 402 and Counter(x[2] for x in marks.values()) ==
            Counter({"accepted": 329, "declined": 1, None: 72}), "diagnostic coverage")
    if label == "01":
        reference.update(marks)
    require(marks == reference, "marker change across windows")


def usage(window, label, resources, failed):
    report = window["report"]
    for profile, jobs in window["sessions"].items():
        rss = {}
        for job in jobs:
            api, arm = job["api"], job["arm"]
            rss.setdefault((api, arm, bool(job["block"])), []).append(job["rss"])
            for call in job["calls"]:
                rec = call["record"]
                if rec["status"] != "ok":
                    failed.append([label, profile, job["name"], api, arm, call["case"], rec["status"],
                                   rec.get("http_status"), rec.get("failure_body"),
                                   rec[api + "_ns"], call["wall"]])
        part = report["results"][profile]
        for (api, arm, timed), samples in sorted(rss.items()):
            common = [label, profile, api, arm, len(samples), max(samples)]
            if not timed:
                resources.append([*common, "diagnostic", "-", *[None] * 6])
                continue
            for phase in ("first", "repeat"):
                table = part["timing"][api + "_" + phase]["overall"]["clocks"]
                for clock in ("native", "wall"):
                    values = table[clock]["latency"][arm]
                    resources.append([*common, phase, clock, values["count"], values["sum_ns"],
                                      values["p50_ns"], values["p95_ns"], values["p99_ns"],
                                      f"{Decimal(values['count'] * 10**9) / values['sum_ns']:.6f}"])


def stability(summary):
    rows = []
    for (label, profile, key, group, comp), first in summary.items():
        if label != "01" or comp not in MEASURES:
            continue
        data = [summary[i, profile, key, group, comp] for i in ("01", "02", "03")]
        tiers = {row["band"] for row in data}
        stable = "below" if tiers == {-1} else "above" if tiers == {1} else "-"
        api, phase = key.split("_")
        rows.append([profile, api, phase, group, comp,
                     *[f"{r['delta']:+.5f}" for r in data], stable])
    return tsv("profile api pass group comparison w1_pct w2_pct w3_pct consistent_2pct", rows)


class Tables:
    def __init__(self):
        self.resource, self.failures, self.all_rows, self.case_rows = [], [], [], []
        self.summary, self.reference, self.context = {}, {}, {}

    def add(self, label, window, credits):
        self.context[label] = (window["context"], window["snapshots"], dict(credits))
        diagnose(window["report"], label, self.reference)
        usage(window, label, self.resource, self.failures)
        summarize(window["report"], label, self.all_rows, self.case_rows, self.summary)

    def files(self):
        require(len(self.failures) == 30 and len(self.context) == 3, "all failures retained")
        return {
            "resources.tsv": tsv("window profile api arm workers max_peak_rss_bytes pass clock count "
                                 "sum_ns p50_ns p95_ns p99_ns serial_qps", self.resource),
            "failures.tsv": tsv("window profile job api arm case cause http_code error_sha256 native_ns "
                                "wall_ns", self.failures),
            "markers.tsv": tsv("profile arm case status verdict marker direct " + " ".join(MARKERS),
                               [[*k, *v] for k, v in sorted(self.reference.items())]),
            "effects.tsv": tsv("window profile api pass group ratio time_gm change_pct slower_blocks blocks "
                               "omit_low omit_high slower_cases cases worst worst_change_pct losses", self.all_rows),
            "cases.tsv": tsv("window profile api pass ratio case time_gm change_pct loss slower_blocks blocks",
                             self.case_rows),
            "stability.tsv": stability(self.summary),
        }
