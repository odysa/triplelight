"""Independent aggregation of registered integer clocks. Check against the original per-profile reports."""

from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isclose, log
from packet import check

ARMS = "SUPCBALIT"
PRIMARY = "IT LI LT AI AT ST UT SU".split()
PAIRS = ["".join(pair) for pair in combinations(ARMS, 2)]
HEAD = "profile api pass clock "


class Tables:
    def __init__(self):
        self.tables = {
            "overview": ["profile api pass " + " ".join(PRIMARY) + " worst_IT worst_IT_ratio slower_IT"],
            "labels": [HEAD + "case " + " ".join(PRIMARY) + " T_faster_blocks"],
            "footprint": [
                "profile api case cohort n rows L_seeks I_seeks T_seeks I_ids T_ids T_id_peak I_fresh T_fresh I_stack T_stack L_search I_search T_search T_output T_component"
            ],
            "blocks": [HEAD + "block " + " ".join(a + "_ns" for a in ARMS)],
            "clocks": [HEAD + "arm n sum_ns p50_ns p95_ns p99_ns serial_qps max_worker_rss_bytes"],
            "contrasts": [
                HEAD
                + "baseline treatment ratio min_block max_block faster_blocks slower_cases worst_case worst_ratio"
            ],
            "regressions": [HEAD + "baseline treatment case ratio faster_blocks"],
            "coverage": [
                "profile api arm phase assigned matches refusals accepted declined fallback_matches no_marker max_worker_rss_bytes"
            ],
            "pressure": [
                "profile api arm case outcome rows mode decision candidates_model candidates_seen count_kind id_capacity rank_bytes stack_capacity scc_bytes basis search_array_bytes id_bytes fresh_bytes stack_bytes id_peak_bytes output_bytes component_peak_bytes count_seeks fill_seeks edge_seeks order_seeks"
            ],
        }

    def add(self, key, *values):
        self.tables[key].append(
            "\t".join(format(x, ".8f") if isinstance(x, float) else str(x) for x in values)
        )

    def texts(self):
        return {
            name: "\n".join([header.replace(" ", "\t"), *lines]) + "\n"
            for name, (header, *lines) in self.tables.items()
        }


def check_mean(x, y):
    check(isclose(x, y, rel_tol=2e-13, abs_tol=0), "floating metric")


def estimates(data, clock, cases, report):
    axis = report["clocks"]["wall" if clock == "wall_ns" else "native"]
    blocks = range(1, 19)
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
    if name not in ("small", "expanded"):
        check(not cells, "pressure timing")
        return
    panel = sorted(k for k, c in cases.items() if c["group"])
    check(len(panel) == 11 and len(cells) == 4, "panel dimensions")
    for key, data in sorted(cells.items()):
        api, phase = key.split("_")
        old = reported[key]
        check(
            len(data) == 18 * 9 * 11 and sorted(old["cases"]) == panel and old["native"] == api + "_ns",
            "complete timing",
        )
        for axis, clock in (("native", api + "_ns"), ("wall", "wall_ns")):
            head = name, api, phase, clock
            full = estimates(data, clock, panel, old["overall"])
            singles = {q: estimates(data, clock, [q], old["cases"][q]) for q in panel}
            for q in panel:
                tables.add(
                    "labels", *head, q, *(singles[q][pair][0] for pair in PRIMARY), singles[q]["IT"][1]
                )
            for block in range(1, 19):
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
                    if pair == "IT":
                        order = PRIMARY
                        tables.add(
                            "overview", *head[:3], *(full[k][0] for k in order), worst, minimum, slower
                        )


class Summary:
    def __init__(self, name, tables, cases):
        self.name, self.tables, self.cases = name, tables, cases
        self.calls = defaultdict(Counter)
        self.rss = {api + "_" + a: [] for api in ("ids", "http") for a in ARMS}
        self.cells = defaultdict(dict)
        self.events = []
        self.diagnostic_rss = {}
        self.refusals = []

    def worker(self, job, peak):
        if job["block"]:
            self.rss[job["api"] + "_" + job["arm"]].append(peak)
        else:
            self.diagnostic_rss[job["api"] + "_" + job["arm"]] = peak

    def add(self, job, row, peak, count, diagnostic):
        api, arm = job["api"], job["arm"]
        phase, q = row["phase"], row["case"]
        rec = row["record"]
        ok = rec["status"] == "ok"
        event = row["score"]["event"]
        key = api, arm, phase
        group = self.calls[key]
        group["assigned"] += 1
        group["matches" if ok else "refusals"] += 1
        group["rss"] = max(group["rss"], peak)
        if job["block"]:
            check(ok and not event, "unscorable timing")
            self.cells[api + "_" + phase][job["block"], arm, q] = {
                api + "_ns": rec[api + "_ns"],
                "wall_ns": row["end_ns"] - row["start_ns"],
            }
            return
        group[event["status"] if event else "absent"] += 1
        group["fallback"] += int(bool(event and event["status"] == "declined" and ok))
        self.events.append(diagnostic)
        if not ok:
            self.refusals.append(
                dict(
                    job=job["name"],
                    api=api,
                    arm=arm,
                    phase=phase,
                    case=q,
                    reason="memory_limit",
                    trace_error=None,
                )
            )
        if self.cases[q]["policy"] == "pressure":
            e = event or {}
            basis = diagnostic["interpretation"] or {}
            payload = diagnostic["payload"] or {}
            self.tables.add(
                "pressure",
                self.name,
                api,
                arm,
                q,
                "match" if ok else "refusal",
                count,
                e.get("mode", "-"),
                e.get("status", "-"),
                self.cases[q]["stats"]["candidates"],
                e.get("candidates", "-"),
                basis.get("candidates", "-"),
                *(e.get(k, "-") for k in ("id_capacity", "rank_bytes", "stack_capacity", "scc_bytes")),
                basis.get("scc_bytes", "-"),
                payload.get("search_array_bytes", "-"),
                payload.get("candidate_id_bytes", "-"),
                *(
                    e.get(k, "-")
                    for k in (
                        "fresh_bytes",
                        "stack_bytes",
                        "id_peak_bytes",
                        "output_bytes",
                        "component_peak_bytes",
                    )
                ),
                *(e.get(k, "-") for k in ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks")),
            )

    def finish(self, old, independent):
        totals = Counter()
        activation = {}
        for group, data in sorted(self.calls.items()):
            totals.update(data)
            api, arm, phase = group
            recorded = independent["by_group"]["/".join(group)]
            check(
                data["matches"] == recorded.get("match", 0)
                and data["refusals"] == recorded.get("refusal", 0),
                "independent totals",
            )
            check(data["assigned"] == data["matches"] + data["refusals"], "assignment")
            marks = ["-"] * 4
            if phase == "diagnostic":
                marks = [data[k] for k in ("accepted", "declined", "fallback", "absent")]
                check(
                    old["diagnostic_admission"][api + "_" + arm]
                    == dict(
                        assigned=data["assigned"],
                        correct=data["matches"],
                        accepted=marks[0],
                        declined=marks[1],
                        declined_correct=marks[2],
                        unavailable=marks[3],
                        memory_limit=data["refusals"],
                        unverified=0,
                        blocked=0,
                    ),
                    "admission counts",
                )
                for key, count in zip(
                    ("accepted", "declined", "no_marker"), (marks[0], marks[1], marks[3]), strict=True
                ):
                    if count:
                        activation[f"{api}/{arm}/{key}"] = count
            self.tables.add(
                "coverage",
                self.name,
                api,
                arm,
                phase,
                data["assigned"],
                data["matches"],
                data["refusals"],
                *marks,
                data["rss"],
            )
        check(
            activation == independent["routes"] and not independent["route_errors"],
            "independent route totals",
        )
        check(self.diagnostic_rss == old["diagnostic_rss_bytes"], "diagnostic peak")
        footprints(self.name, self.cases, self.events, self.tables)
        n = totals["assigned"]
        check(
            old["coverage"]
            == dict(
                assigned=n,
                attempted=n,
                correct=totals["matches"],
                failed=totals["refusals"],
                blocked=0,
                unverified=0,
            ),
            "coverage",
        )
        check(
            old["worker_rss_bytes"] == self.rss and old["timing_evidence"] == bool(self.cells),
            "RSS or timing eligibility",
        )
        check(old["diagnostic"] == self.events and old["failures"] == self.refusals, "diagnostic records")
        timings(self.name, self.tables, self.cases, old["timing"], self.cells, self.rss)
        return totals


def footprints(name, cases, events, tables):
    panels = {(r["api"], r["arm"], r["case"]): r for r in events}
    for api in ("http", "ids"):
        for key, c in sorted(cases.items()):
            if not c["group"] and c["policy"] != "pressure":
                continue
            trio = [panels[api, a, key] for a in "LIT"]
            check(
                all(
                    r["event"] and r["event"]["status"] == "accepted" and r["verdict"] == "match"
                    for r in trio
                ),
                "missing L/I/T search",
            )
            _, i, t = [r["event"] for r in trio]
            check(
                i["edge_seeks"] == t["edge_seeks"] and i["fresh_bytes"] == t["fresh_bytes"],
                "bitset accounting",
            )
            check(
                t["component_peak_bytes"]
                == max(
                    t["id_peak_bytes"],
                    t["id_bytes"] + t["scc_bytes"],
                    t["id_bytes"] + t["fresh_bytes"] + t["output_bytes"],
                ),
                "component overlap",
            )
            cohort = (
                "pressure"
                if c["policy"] == "pressure"
                else "ordinary"
                if name in ("small", "expanded")
                else "diagnostic_control"
            )
            tables.add(
                "footprint",
                name,
                api,
                key,
                cohort,
                t["candidates"],
                t["rows"],
                *(r["event"]["edge_seeks"] for r in trio),
                i["id_capacity"] * 8,
                t["id_bytes"],
                t["id_peak_bytes"],
                i["fresh_bytes"],
                t["fresh_bytes"],
                i["stack_bytes"],
                t["stack_bytes"],
                *(r["payload"]["search_array_bytes"] for r in trio),
                t["output_bytes"],
                t["component_peak_bytes"],
            )
