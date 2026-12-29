"""Reconstruct both service clocks and all matched contrasts using integer input times."""

from collections import defaultdict
from math import exp, fsum, isclose, log
from packet import check
from truth import PANEL

ARMS = "SUPC"
PAIRS = ("SU", "UP", "UC", "PC", "SP", "SC")


class Tables:
    def __init__(self):
        self.data = {
            "arms": [
                "campaign profile api pass clock arm n sum_ns p50_ns p95_ns p99_ns service_qps max_worker_rss_bytes"
            ],
            "contrasts": [
                "campaign profile api pass clock baseline treatment ratio_gm faster_blocks slower_cases worst_case worst_gm"
            ],
            "regressions": [
                "campaign profile api pass clock baseline treatment case ratio_gm faster_blocks"
            ],
            "diagnostics": [
                "campaign profile api arm case status answers mode decision arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows worker_rss_bytes"
            ],
            "summary": ["campaign profile api pass SU SP SC UP UC PC worst_SC worst_SC_gm slower_SC_cases"],
        }

    def add(self, table, *values):
        self.data[table].append(
            "\t".join(format(x, ".9f") if isinstance(x, float) else str(x) for x in values)
        )

    def render(self):
        for name, (header, *lines) in self.data.items():
            yield name, "\n".join([header.replace(" ", "\t"), *lines]) + "\n"


def close(a, b):
    check(isclose(a, b, rel_tol=2e-13, abs_tol=0), "clock aggregate")


def audit_scope(observations, clock, cases, expected):
    blocks = range(1, 13)
    totals = {}
    axis = expected["clocks"]["native" if clock != "wall" else "wall"]
    for arm in ARMS:
        rows = [observations[arm, b, q][clock] for b in blocks for q in cases]
        n = len(rows)
        check(
            expected["by_arm"][arm] == dict(assigned=n, correct=n, verdicts={"match": n}), "scored coverage"
        )
        latency = axis["latency"][arm]
        ordered = sorted(rows)
        check(latency["count"] == n and latency["sum_ns"] == sum(rows), "service total")
        for k in (50, 95, 99):
            check(ordered[(n * k + 99) // 100 - 1] == latency[f"p{k}_ns"], "nearest rank")
        close(latency["serial_qps"], n * 1e9 / sum(rows))
        totals[arm] = [sum(observations[arm, b, q][clock] for q in cases) for b in blocks]
        check(totals[arm] == axis["block_totals_ns"][arm], "block totals")
    result = {}
    for a, b in PAIRS:
        item = axis["ratio"][a + "_over_" + b]
        ratios = [x / y for x, y in zip(totals[a], totals[b], strict=True)]
        check(item["per_block"] == ratios, "paired ratios")
        value = exp(fsum(map(log, ratios)) / len(ratios))
        close(item["gm"], value)
        result[a + b] = value, sum(x > 1 for x in ratios)
    return result


def performance(label, profile, report, times, rss, tables):
    check(set(times) == set(report), "timing cells")
    if profile in {"control", "pressure"}:
        check(not report, "no pressure scoring")
        return
    check(len(times) == 4, "two APIs and passes")
    for key, rows in sorted(times.items()):
        api, phase = key.split("_")
        cell = report[key]
        check(cell["native"] == api + "_ns" and set(cell["cases"]) == PANEL, "panel")
        for axis, clock in (("native", api), ("wall", "wall")):
            head = (label, profile, api, phase, clock + "_ns")
            overall = audit_scope(rows, clock, sorted(PANEL), cell["overall"])
            each = {q: audit_scope(rows, clock, [q], record) for q, record in sorted(cell["cases"].items())}
            for arm in ARMS:
                service = cell["overall"]["clocks"][axis]["latency"][arm]
                names = ("count", "sum_ns", "p50_ns", "p95_ns", "p99_ns", "serial_qps")
                tables.add("arms", *head, arm, *(service[k] for k in names), max(rss[api + "_" + arm]))
            for pair in PAIRS:
                gm, wins = overall[pair]
                reg = []
                for q, r in each.items():
                    effect, w = r[pair]
                    if effect < 1:
                        reg.append(q)
                        tables.add("regressions", *head, *pair, q, effect, w)
                worst, name = min((r[pair][0], q) for q, r in each.items())
                tables.add("contrasts", *head, *pair, gm, wins, len(reg), name, worst)
                if axis == "native":
                    item = cell["worst_native"]["_over_".join(pair)]
                    check((item["case"], item["slower_cases"]) == (name, len(reg)), "worst regression")
                    close(item["gm"], worst)
            if axis == "native":
                worst = cell["worst_native"]["S_over_C"]
                tables.add(
                    "summary",
                    *head[:4],
                    *(overall[x][0] for x in ("SU", "SP", "SC", "UP", "UC", "PC")),
                    worst["case"],
                    worst["gm"],
                    worst["slower_cases"],
                )


class Ledger:
    """Retain failures as outcomes. Only complete, correct ordinary panels can contribute timing."""

    def __init__(self, label, profile, tables):
        self.head = label, profile
        self.tables = tables
        self.events = []
        self.failures = []
        self.rss = {api + "_" + a: [] for api in ("http", "ids") for a in ARMS}
        self.times = defaultdict(dict)
        self.processed = 0

    def worker(self, job, rss):
        if job["block"]:
            self.rss[job["api"] + "_" + job["arm"]].append(rss)

    def add(self, job, phase, name, row, event, rss, count):
        self.processed += 1
        api, a, b = job["api"], job["arm"], job["block"]
        where = dict(job=job["name"], api=api, arm=a, phase=phase, case=name)
        rec = row["record"]
        status = rec["status"]
        if status != "ok":
            self.failures.append(dict(**where, reason=status, trace_error=None))
        if b == 0:
            self.events.append(dict(**where, status=status, verdict=row["score"]["verdict"], event=event))
            names = "mode status arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
            self.tables.add(
                "diagnostics",
                *self.head,
                api,
                a,
                name,
                status,
                count,
                *((event or {}).get(k, "-") for k in names),
                rss,
            )
        else:
            cell = self.times[api + "_" + phase]
            check(status == "ok" and (a, b, name) not in cell, "invalid timed assignment")
            cell[a, b, name] = {api: rec[api + "_ns"], "wall": row["end_ns"] - row["start_ns"]}

    def finish(self, plan, report):
        n, f = self.processed, len(self.failures)
        check(f == (18 if self.head[1] == "pressure" else 0), "registered archive failures")
        check(
            report["coverage"]
            == dict(assigned=n, attempted=n, correct=n - f, failed=f, blocked=0, unverified=0)
            and n == plan["assigned"],
            "coverage",
        )
        check(
            report["failures"] == self.failures and report["diagnostic"] == self.events,
            "events or failures",
        )
        check(
            report["worker_rss_bytes"] == self.rss and report["timing_evidence"] == bool(self.times),
            "metrics eligibility",
        )
        performance(*self.head, report["timing"], self.times, self.rss, self.tables)
