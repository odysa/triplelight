"""Independent aggregation of registered integer clocks. Check against the original per-profile reports."""

from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isclose, log
from packet import need as check, captures

ARMS = "SUITVK"
BLOCKS = range(1, 13)
TIMED = ("small", "expanded")
PRIMARY = "TK IK VK IT SU SK UK".split()
PAIRS = ["".join(pair) for pair in combinations(ARMS, 2)]
HEAD = "profile api pass clock "


class Tables:
    def __init__(self):
        self.tables = {
            "overview": [
                "profile api pass "
                + " ".join(PRIMARY)
                + " K_faster_blocks worst_TK worst_TK_ratio slower_TK"
            ],
            "tradeoffs": [
                "profile api cohort cases both K_only T_only neither K_search_lower equal_search K_search_higher K_peak_lower equal_peak K_peak_higher"
            ],
            "labels": [HEAD + "case " + " ".join(PAIRS)],
            "strata": [HEAD + "stratum n_cases " + " ".join(PAIRS)],
            "blocks": [HEAD + "block " + " ".join(a + "_ns" for a in ARMS)],
            "clocks": [HEAD + "arm n sum_ns p50_ns p95_ns p99_ns serial_qps max_worker_rss_bytes"],
            "contrasts": [
                HEAD
                + "baseline treatment ratio min_block max_block faster_blocks slower_cases worst_case worst_ratio"
            ],
            "regressions": [HEAD + "baseline treatment case ratio faster_blocks"],
            "coverage": [
                "profile api arm phase assigned matches refusals accepted declined matched_fallback no_marker stack_full rss_peak_bytes"
            ],
            "decisions": ["profile api case cohort expected_rows S U I T V K"],
            "pressure": [
                "profile api arm case limit_MiB outcome decision candidates_model observed count_kind rows_staged search_bytes stack_bytes component_peak_bytes stack_full active_peak depth_peak bucket_peak"
            ],
            "inverse": [
                "profile api case cohort decision candidates staged_rows capacity active_peak depth_peak bucket_peak stack_full required inferred_bound fixed_bytes id_bytes stack_bytes search_bytes output_bytes component_peak_bytes E_low E_high"
            ],
            "paired": [
                "profile api case cohort ref arm count_delta fill_delta edge_delta survey_delta order_delta total_delta ref_search_bytes search_bytes ref_peak_bytes peak_bytes"
            ],
            "challenge": [
                "api case candidates depth_needed active_needed T_floor T_decision K_decision K_capacity K_active K_depth K_bucket K_full K_peak K_api"
            ],
        }

    def add(self, key, *values):
        check(len(self.tables[key][0].split()) == len(values), "table columns " + key)
        self.tables[key].append(
            "\t".join(format(x, ".8f") if isinstance(x, float) else str(x) for x in values)
        )

    def profile(self, p, cases, jobs, independent, audit, attempts):
        name = p["name"]
        cells = defaultdict(dict)
        for job in jobs:
            if job["block"]:
                for row in attempts[job["name"]]:
                    api = job["api"]
                    cells[api + "_" + row["phase"]][job["block"], job["arm"], row["case"]] = {
                        api + "_ns": row["native"],
                        "wall_ns": row["wall"],
                    }
        for group, counts in sorted(independent["by_group"].items()):
            api, arm, phase = group.split("/")
            key = api + "_" + arm
            n = sum(counts.values())
            correct, failed = counts.get("match", 0), counts.get("refusal", 0)
            check(n == correct + failed, "response classes")
            if phase == "diagnostic":
                a = audit["diagnostic_admission"][key]
                check(
                    (a["assigned"], a["correct"], a["memory_limit"]) == (n, correct, failed),
                    "diagnostic totals",
                )
                marks = [
                    a[k]
                    for k in ("accepted", "declined", "declined_correct", "unavailable", "stack_full")
                ]
                rss = audit["diagnostic_rss_bytes"][key]
            else:
                marks = ["-"] * 5
                rss = max(audit["worker_rss_bytes"][key])
            self.add("coverage", name, api, arm, phase, n, correct, failed, *marks, rss)
        diagnostics(self, p, cases, independent, audit)
        timings(name, self, cases, audit["timing"], cells, audit["worker_rss_bytes"])

    def texts(self):
        return {
            name: "\n".join([header.replace(" ", "\t"), *lines]) + "\n"
            for name, (header, *lines) in self.tables.items()
        }


def check_mean(x, y):
    check(isclose(x, y, rel_tol=2e-13, abs_tol=0), "floating metric")


def estimates(data, clock, cases, report):
    axis = report["clocks"]["wall" if clock == "wall_ns" else "native"]
    blocks = BLOCKS
    totals = {}
    for arm in ARMS:
        samples = [data[block, arm, q][clock] for block in blocks for q in cases]
        ordered = sorted(samples)
        n = len(samples)
        check(
            report["by_arm"][arm] == dict(assigned=n, correct=n, verdicts={"match": n}),
            "eligible observations",
        )
        service = axis["latency"][arm]
        check(service["sum_ns"] == sum(samples) and service["count"] == n, "service time")
        for k in (50, 95, 99):
            check(service[f"p{k}_ns"] == ordered[(k * n + 99) // 100 - 1], "nearest rank")
        check_mean(service["serial_qps"], n * 1e9 / sum(samples))
        totals[arm] = [sum(data[b, arm, q][clock] for q in cases) for b in blocks]
    check(axis["block_totals_ns"] == totals, "block totals")
    result = {}
    for a, b in PAIRS:
        ratios = [x / y for x, y in zip(totals[a], totals[b], strict=True)]
        gm = exp(fsum(map(log, ratios)) / len(ratios))
        old = axis["ratio"][a + "_over_" + b]
        check(old["per_block"] == ratios, "paired ratios")
        check_mean(old["gm"], gm)
        result[a + b] = (gm, sum(x > 1 for x in ratios), min(ratios), max(ratios))
    return result


def timings(name, tables, cases, reported, cells, rss):
    check(set(reported) == set(cells), "scored panels")
    if name not in TIMED:
        check(not cells, "pressure timing")
        return
    panel = sorted(k for k, c in cases.items() if c["group"])
    check(len(panel) == 11 and len(cells) == 4, "panel dimensions")
    strata = defaultdict(list)
    for q in panel:
        shape = cases[q]["stats"]
        key = (
            "other_arity"
            if shape["arms"] != 2
            else "binary_nonempty"
            if shape["candidates"]
            else "binary_empty"
        )
        strata[key].append(q)
    for key, data in sorted(cells.items()):
        api, phase = key.split("_")
        old = reported[key]
        check(
            len(data) == len(BLOCKS) * len(ARMS) * len(panel)
            and sorted(old["cases"]) == panel
            and old["native"] == api + "_ns",
            "complete timing",
        )
        for axis, clock in (("native", api + "_ns"), ("wall", "wall_ns")):
            head = name, api, phase, clock
            full = estimates(data, clock, panel, old["overall"])
            singles = {q: estimates(data, clock, [q], old["cases"][q]) for q in panel}
            check(old["strata"].keys() == strata.keys(), "strata")
            for kind, qs in sorted(strata.items()):
                item = old["strata"][kind]
                check(item["queries"] == qs, "stratum membership")
                effects = estimates(data, clock, qs, item)
                tables.add("strata", *head, kind, len(qs), *(effects[k][0] for k in PAIRS))
            for q in panel:
                tables.add("labels", *head, q, *(singles[q][pair][0] for pair in PAIRS))
            for block in BLOCKS:
                tables.add(
                    "blocks", *head, block, *(sum(data[block, a, q][clock] for q in panel) for a in ARMS)
                )
            for arm in ARMS:
                lat = old["overall"]["clocks"][axis]["latency"][arm]
                fields = ("count", "sum_ns", "p50_ns", "p95_ns", "p99_ns", "serial_qps")
                tables.add("clocks", *head, arm, *(lat[k] for k in fields), max(rss[api + "_" + arm]))
            for pair in PAIRS:
                gm, faster, lo, hi = full[pair]
                slower = 0
                for q, obs in singles.items():
                    value, w, _, _ = obs[pair]
                    if value < 1:
                        slower += 1
                        tables.add("regressions", *head, *pair, q, value, w)
                minimum, worst = min((x[pair][0], q) for q, x in singles.items())
                tables.add("contrasts", *head, *pair, gm, lo, hi, faster, slower, worst, minimum)
                if axis == "native":
                    ref = old["worst_native"]["_over_".join(pair)]
                    check(ref["case"] == worst and ref["slower_cases"] == slower, "regression summary")
                    check_mean(ref["gm"], minimum)
                    if pair == "TK":
                        tables.add(
                            "overview",
                            *head[:3],
                            *(full[k][0] for k in PRIMARY),
                            faster,
                            worst,
                            minimum,
                            slower,
                        )


def charged(event):
    """Reservation at search, excluding other operators and uncharged attempts."""
    if not event or not event["scc_bytes"]:
        return 0 if event and event["status"] == "accepted" else "-"
    return event["scc_bytes"] + event.get("id_bytes", 8 * event.get("id_capacity", 0))


def outcome(record):
    event = record["event"]
    mode = event["status"] if event else "no_marker"
    fate = {"match": "match", "memory_limit": "refusal"}[record["verdict"]]
    return captures.classification(mode, fate)


def diagnostics(tables, p, cases, results, report):
    name = p["name"]
    ledger = {(r["api"], r["case"], r["arm"]): r for r in report["diagnostic"]}
    check(len(ledger) == len(cases) * 12, "diagnostic count")
    sparse = {(e["api"], e["case"]): e for e in results["sparse"]}
    tally = Counter()
    by_panel = defaultdict(Counter)
    for api in ("http", "ids"):
        for case, c in sorted(cases.items()):
            panel = name in TIMED and c["group"]
            stress = name == "adversary" or c["policy"] == "pressure"
            category = (
                "challenge"
                if name == "adversary"
                else "pressure"
                if stress
                else "timed_panel"
                if panel
                else "control"
            )
            rows = {a: ledger[api, case, a] for a in ARMS}
            actions = {a: outcome(row) for a, row in rows.items()}
            tables.add("decisions", name, api, case, category, len(c["expected"]), *actions.values())
            for a, row in rows.items():
                tally[api + "/" + a + "/" + actions[a]] += 1
                if stress:
                    e = row["event"] or {}
                    basis = row["interpretation"] or {}
                    tables.add(
                        "pressure",
                        name,
                        api,
                        a,
                        case,
                        p["memory_mib"],
                        row["verdict"],
                        e.get("status", "-"),
                        c["stats"]["candidates"],
                        e.get("candidates", "-"),
                        basis.get("candidates", "-"),
                        e.get("rows", "-"),
                        charged(e),
                        *(
                            e.get(k, "-")
                            for k in (
                                "stack_bytes",
                                "component_peak_bytes",
                                "stack_full",
                                "active_peak",
                                "depth_peak",
                                "bucket_peak",
                            )
                        ),
                    )
            if category != "control":
                contrast(by_panel[api, category], rows)
            if case == "selective":
                check(
                    all(ledger[api, "base", a]["event"] == r["event"] for a, r in rows.items()),
                    "filtered path",
                )
            k = rows["K"]["event"]
            if not k:
                continue
            summary = sparse.pop((api, case))
            slots, rem = divmod(k["stack_bytes"], 14)
            check(
                not rem and slots == summary["slots"] and actions["K"] == summary["disposition"],
                "slot allocation",
            )
            if slots:
                verify_capacity(p["memory_mib"] << 20, k, summary)
            tables.add(
                "inverse",
                name,
                api,
                case,
                category,
                k["status"],
                k["candidates"],
                k["rows"],
                slots,
                *(k[key] for key in ("active_peak", "depth_peak", "bucket_peak", "stack_full")),
                summary.get("required", "-"),
                summary.get("inferred_ceiling", "-"),
                k["scc_bytes"] - k["stack_bytes"],
                k["id_bytes"],
                k["stack_bytes"],
                charged(k),
                k["output_bytes"],
                k["component_peak_bytes"],
                *summary.get("external_bytes_interval", ("-", "-")),
            )
            if name == "adversary":
                challenge(tables, api, case, k, summary, rows)
            for effect in results["effects"]:
                if effect["api"] == api and effect["case"] == case:
                    pair(tables, name, category, rows, effect)
    check(not sparse and tally == results["diagnostic_outcomes"], "decisions")
    for (api, cohort), counts in sorted(by_panel.items()):
        for phase in ("search", "peak"):
            check(
                sum(counts[phase, i] for i in (-1, 0, 1)) == counts["both"], "unpaired budget comparison"
            )
        tables.add(
            "tradeoffs",
            name,
            api,
            cohort,
            counts["cases"],
            counts["both"],
            counts["K"],
            counts["T"],
            counts["neither"],
            *(counts[phase, i] for phase in ("search", "peak") for i in (-1, 0, 1)),
        )


def contrast(counts, rows):
    counts["cases"] += 1
    winners = [a for a in ("T", "K") if outcome(rows[a]) == "accepted_match"]
    if len(winners) < 2:
        counts[winners[0] if winners else "neither"] += 1
        return
    counts["both"] += 1

    def sign(delta):
        return (delta > 0) - (delta < 0)

    t, k = (rows[a]["event"] for a in winners)
    counts["search", sign(charged(k) - charged(t))] += 1
    counts["peak", sign(k["component_peak_bytes"] - t["component_peak_bytes"])] += 1


def verify_capacity(limit, e, summary):
    """Test both interval endpoints and reject either adjacent integer."""
    n = e["candidates"]
    used = e["id_bytes"] + 2 * e["fresh_bytes"] + 2 * ((n + 63) // 64)
    cap = summary["slots"]

    def fit(x):
        return min(65535, n, max(0, (limit - used - x) // 14)) == cap

    lo, hi = summary["external_bytes_interval"]
    check(
        0 <= lo <= hi and fit(lo) and fit(hi) and (lo == 0 or not fit(lo - 1)) and not fit(hi + 1),
        "outside interval",
    )
    check(used + 14 * cap == charged(e), "bucket and bitmap charge")
    check(
        e["component_peak_bytes"]
        == max(charged(e), e["id_peak_bytes"], e["id_bytes"] + e["fresh_bytes"] + e["output_bytes"]),
        "component overlap",
    )


def challenge(tables, api, case, k, s, rows):
    from challenges import budget

    model = next(row for row in budget() if row["case"] == case)
    floor = model["direct_floor"]["T"]
    t = rows["T"]["event"]
    need = model["stack_needed"]
    check(model["n"] == k["candidates"] and need == s["required"], "challenge support")
    check((need > s["slots"]) == bool(k["stack_full"]), "saturation")
    if floor > 1 << 20:
        check(t["status"] == "declined", "impossible direct admission")
    tables.add(
        "challenge",
        api,
        case,
        k["candidates"],
        model["depth_needed"],
        need,
        floor,
        t["status"],
        k["status"],
        s["slots"],
        s["active"],
        s["depth"],
        s["bucket"],
        s["full"],
        s["component_peak_bytes"],
        rows["K"]["verdict"],
    )


def pair(tables, name, category, rows, entry):
    ref, arm = entry["baseline"], entry["arm"]
    check(all(outcome(rows[a]) == "accepted_match" for a in (ref, arm)), "unverified pair")
    x, y = rows[ref]["event"], rows[arm]["event"]
    fields = ("count_seeks", "fill_seeks", "edge_seeks", "survey_seeks", "order_seeks")
    delta = {key: y.get(key, 0) - x.get(key, 0) for key in fields}
    change = sum(delta.values())
    check(entry["delta"] == delta and entry["net_saved"] == -change, "signed probe difference")
    check(entry["search_delta"] == y["scc_bytes"] - x["scc_bytes"], "search state delta")
    tables.add(
        "paired",
        name,
        entry["api"],
        entry["case"],
        category,
        ref,
        arm,
        *delta.values(),
        change,
        charged(x),
        charged(y),
        x.get("component_peak_bytes", "-"),
        y.get("component_peak_bytes", "-"),
    )
