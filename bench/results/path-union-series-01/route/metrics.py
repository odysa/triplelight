"""Independent aggregation of registered integer clocks. Check against the original per-profile reports."""

from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isclose, log
from packet import check

ARMS = "SUITRV"
BLOCKS = range(1, 13)
TIMED = ("small", "expanded", "adversary")
PRIMARY = "TR RV TV IT SU SR UR".split()
PAIRS = ["".join(pair) for pair in combinations(ARMS, 2)]
HEAD = "profile api pass clock "


class Tables:
    def __init__(self):
        self.tables = {
            "overview": [
                "profile api pass "
                + " ".join(PRIMARY)
                + " R_faster_blocks worst_TR worst_TR_ratio slower_TR"
            ],
            "labels": [HEAD + "case " + " ".join(PAIRS)],
            "strata": [HEAD + "stratum n_cases " + " ".join(PAIRS)],
            "probes": [
                "profile api case cohort arms candidates rows I_bytes T_bytes T_peak T_component T_count T_fill T_edge T_order R_singleton R_directed R_unsaved V_singleton V_directed V_unsaved T_total R_total V_total R_minus_T V_minus_R V_minus_T"
            ],
            "deltas": ["profile api case baseline compared count fill survey edge order total"],
            "adoption": [
                "profile api arm panel_cases candidates binary_candidates singleton directed edge_saved unsaved"
            ],
            "mechanism": [
                "profile api cases T_total R_total V_total R_minus_T V_minus_R V_minus_T V_fill_delta V_survey_delta V_edge_delta V_cheaper V_tied V_costlier"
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
                "profile api arm case outcome rows mode decision candidates_model candidates_seen count_kind search_array_bytes id_bytes fresh_bytes stack_bytes id_peak_bytes output_bytes component_peak_bytes count_seeks fill_seeks survey_seeks edge_seeks order_seeks"
            ],
        }

    def add(self, key, *values):
        check(len(self.tables[key][0].split()) == len(values), "table columns " + key)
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
    check(len(panel) == (8 if name == "adversary" else 11) and len(cells) == 4, "panel dimensions")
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
                    if pair == "TR":
                        tables.add(
                            "overview",
                            *head[:3],
                            *(full[k][0] for k in PRIMARY),
                            faster,
                            worst,
                            minimum,
                            slower,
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
                *(
                    e.get(k, "-")
                    for k in ("count_seeks", "fill_seeks", "survey_seeks", "edge_seeks", "order_seeks")
                ),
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
        probes(
            self.name, self.cases, self.events, self.tables, old["probe_deltas"], independent["effects"]
        )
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
        check(
            old["diagnostic"] == self.events and old["failures"] == self.refusals, "diagnostic records"
        )
        timings(self.name, self.tables, self.cases, old["timing"], self.cells, self.rss)
        return totals


FIELDS = ("count_seeks", "fill_seeks", "survey_seeks", "edge_seeks", "order_seeks")


def difference(before, after):
    change = {f: after.get(f, 0) - before.get(f, 0) for f in FIELDS}
    return dict(**change, total=sum(change.values()))


def compare(baseline, arm, event, effect):
    """Check both independent score signs and the counter partition."""
    delta = difference(baseline, event)
    saved = -delta["total"]
    edges = -delta["edge_seeks"]
    shifted = -delta["fill_seeks"]
    directed = event["directed"]
    survey = event["survey_seeks"]
    check(0 <= edges <= directed and 0 <= shifted <= survey, "impossible savings")
    check(not delta["count_seeks"] and not delta["order_seeks"], "other seek changes")
    check(arm == "V" or survey == 0, "passive routing paid for a survey")
    check(
        effect
        == dict(
            singleton=event["singleton"],
            directed=directed,
            unsaved=directed - edges,
            edge_saved=edges,
            fill_shifted=shifted,
            survey=survey,
            net_saved=saved,
            change="gain" if saved > 0 else "loss" if saved < 0 else "tie",
        ),
        "independent probe attribution",
    )
    return event["singleton"], directed, directed - edges


def probes(name, cases, events, tables, reported, independent):
    expected = {(r["api"], r["case"], r["baseline"], r["compared"]): r["delta"] for r in reported}
    check(len(expected) == len(reported), "repeated counter pair")
    effects = {
        (r["api"], r["case"], r["arm"]): {k: v for k, v in r.items() if k not in ("api", "case", "arm")}
        for r in independent
    }
    check(len(effects) == len(independent), "repeated attribution")
    records = defaultdict(dict)
    for row in events:
        if e := row["event"]:
            check(e["status"] == "accepted" and row["verdict"] == "match", "unmatched diagnosis")
            records[row["api"], row["case"]][row["arm"]] = e
    if "selective" in cases:
        # The observed FILTER is downstream of the same path used by base.
        # This extra historical check links it to the base counter witness.
        for api in ("http", "ids"):
            check(
                records[api, "selective"] == records[api, "base"] and records[api, "base"],
                "filtered path changed",
            )
    totals = defaultdict(Counter)
    adoptions = defaultdict(Counter)
    for (api, q), x in sorted(records.items()):
        check(set(x) == set("ITRV"), "incomplete counter comparison")
        i, t, r, v = (x[a] for a in "ITRV")
        check(
            i["edge_seeks"] == t["edge_seeks"] and i["fill_seeks"] == t["fill_seeks"],
            "compressed control",
        )
        check(
            all(t[k] == r[k] == v[k] for k in t if k not in ("mode", "edge_seeks", "fill_seeks")),
            "heap or order drift",
        )
        check(r["fill_seeks"] == t["fill_seeks"], "passive fill")
        deltas = {}
        for a, b in ("IT", "TR", "RV", "TV"):
            delta = difference(x[a], x[b])
            check(delta == expected.pop((api, q, a, b), None), "producer probe delta")
            tables.add("deltas", name, api, q, a, b, *delta.values())
            deltas[a + b] = delta
        passive = compare(t, "R", r, effects.pop((api, q, "R"), None))
        survey = compare(t, "V", v, effects.pop((api, q, "V"), None))
        cohort = (
            "challenge"
            if cases[q]["policy"] == "pressure"
            else "timed_panel"
            if cases[q]["group"] and name in TIMED
            else "control"
        )
        counts = [difference({}, e)["total"] for e in (t, r, v)]
        costs = [deltas[k]["total"] for k in ("TR", "RV", "TV")]
        tables.add(
            "probes",
            name,
            api,
            q,
            cohort,
            t["arms"],
            t["candidates"],
            t["rows"],
            8 * i["id_capacity"],
            t["id_bytes"],
            t["id_peak_bytes"],
            t["component_peak_bytes"],
            t["count_seeks"],
            t["fill_seeks"],
            t["edge_seeks"],
            t["order_seeks"],
            *passive,
            *survey,
            *counts,
            *costs,
        )
        if cohort == "timed_panel":
            # One diagnostic per label, not a multiplier for timed passes.
            for arm, (known, called, missed) in (("R", passive), ("V", survey)):
                adoptions[api, arm].update(
                    dict(
                        n=t["candidates"],
                        eligible=t["candidates"] if t["arms"] == 2 else 0,
                        known=known,
                        directed=called,
                        unsaved=missed,
                    )
                )
            change = deltas["RV"]
            category = "cheaper" if costs[1] < 0 else "costlier" if costs[1] > 0 else "tied"
            totals[api].update(dict(zip("TRV", counts, strict=True)))
            totals[api].update(change)
            totals[api].update({"cases": 1, category: 1})
    check(not effects and not expected, "unpaired diagnostics")
    for api, c in sorted(totals.items()):
        for arm in ("R", "V"):
            a = adoptions[api, arm]
            tables.add(
                "adoption",
                name,
                api,
                arm,
                c["cases"],
                a["n"],
                a["eligible"],
                a["known"],
                a["directed"],
                a["directed"] - a["unsaved"],
                a["unsaved"],
            )
        check(c["cases"] == sum(bool(x["group"]) for x in cases.values()), "panel coverage")
        check(c["V"] - c["R"] == c["total"] == sum(c[k] for k in FIELDS), "net delta")
        tables.add(
            "mechanism",
            name,
            api,
            c["cases"],
            c["T"],
            c["R"],
            c["V"],
            c["R"] - c["T"],
            c["total"],
            c["V"] - c["T"],
            c["fill_seeks"],
            c["survey_seeks"],
            c["edge_seeks"],
            c["cheaper"],
            c["tied"],
            c["costlier"],
        )
