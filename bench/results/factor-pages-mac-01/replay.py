"""Recompute five-arm page contrasts using only sanitized, scheduled timing vectors."""

from collections import Counter, defaultdict
import csv
from itertools import combinations
import json
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "measure"))
import audit
import protocol as p
import oracle

HERE = Path(__file__).resolve().parent

PANELS = ("pilot01", "small01", "stress01", "trillion01")
APIS = ("ids", "owned", "http")
ARMS = p.ARMS
REG = p.read(
    HERE / "measure/previous.json", "bede34e86dc5099e35f25267d281e59bc31e3b16c0ec33535423d5dd1ea5759d"
)
PROC = ("exit", "elapsed_ns", "ready_ns", "rss", "sampled_bytes", "samples", "user_us", "kernel_us")
WORK = (
    "page_first",
    "page_runs",
    "page_skipped",
    "page_inner_ranges",
    "page_allocations",
    "page_rank_reads",
    "page_rank_ids",
    "page_merge_runs",
    "page_merge_rows",
    "page_merge_retired",
)
SOURCES = ("cases", "slots", "diagnostics", "witnesses")


def write(folder, tables):
    folder.mkdir()
    for name, rows in tables.items():
        with (folder / (name + ".csv")).open("x", encoding="ascii", newline="") as f:
            writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            for row in rows:
                p.need(row.keys() == rows[0].keys(), "columns")
                formatted = {k: format(v, ".10g") if isinstance(v, float) else v for k, v in row.items()}
                p.need(
                    all(re.fullmatch(r"[-a-zA-Z0-9._|+]*", str(v)) for v in formatted.values()),
                    "nonportable value",
                )
                writer.writerow(formatted)


def load(folder):
    tables = {}
    for name in SOURCES:
        with (folder / (name + ".csv")).open(encoding="ascii", newline="") as f:
            reader = csv.DictReader(f)
            p.need(len(set(reader.fieldnames)) == len(reader.fieldnames), "duplicate columns")
            tables[name] = [
                dict(
                    (k, int(v) if k not in ("api_ns", "wall_ns") and v.lstrip("-").isdigit() else v)
                    for k, v in row.items()
                )
                for row in reader
            ]
    return tables


def timings(slot, job, n):
    status = slot["status"]
    p.need(
        all(slot["api" if k == "mode" else k] == v for k, v in job.items())
        and status in ("unissued", "ok", "memory_limit"),
        "slot identity",
    )
    if status == "unissued":
        p.need(
            job["block"] >= 0 and all(slot[k] == "" for k in (*PROC, "api_ns", "wall_ns", "http_error")),
            "blocked slot has a measurement",
        )
        return []
    p.need(status == "ok" or job["block"] < 0, "unexpected timed failure")
    http = job["mode"] == "http"
    p.need(
        slot["exit"] == (-15 if http else 0)
        and slot["http_error"] == (503 if http and status == "memory_limit" else ""),
        "worker outcome",
    )
    p.need(
        slot["elapsed_ns"] > slot["ready_ns"] > 0 and slot["rss"] > 0 and slot["samples"] > 0, "process"
    )
    p.need(min(slot[k] for k in ("user_us", "kernel_us", "sampled_bytes")) >= 0, "resources")
    ns, wall = ([int(x) for x in slot[k].split("|")] for k in ("api_ns", "wall_ns"))
    p.need(
        len(ns) == len(wall) == n and all(w >= t > 0 for t, w in zip(ns, wall, strict=True)),
        "clock coverage",
    )
    p.need(sum(wall) <= slot["elapsed_ns"] - slot["ready_ns"], "process span")
    return [
        dict(call=i, ns=ns[i], wall_ns=wall[i], block=job["block"], position=job["position"])
        for i in range(n)
    ]


def trace(row, job, case, slot):
    p.need(
        all(row[k] == job[k] for k in ("case", "slot", "arm"))
        and row["api"] == job["mode"]
        and row["status"] == slot["status"],
        "diagnostic slot",
    )
    ok = row["status"] == "ok"
    arm = row["arm"]
    active = bool(case["eligible"]) and arm in p.PAGE_MODES and ok
    p.need(
        row["active"] == (int(active) if ok else "")
        and row["page_mode"] == (p.PAGE_MODES[arm] if active else ""),
        "activation",
    )
    p.need(row["witness"] in ("", "a", "b", "ab") and (ok or not row["witness"]), "role witness")
    if not active:
        p.need(all(row[k] == "" for k in WORK), "unexpected work")
        return
    p.need(
        row["page_first"] in (0, 1) and row["page_skipped"] == min(case["total"], case["offset"]),
        "skipped bindings",
    )
    p.need(all(isinstance(row[k], int) and row[k] >= 0 for k in WORK[:7]), "work counters")
    reads, ids = row["page_rank_reads"], row["page_rank_ids"]
    p.need(
        reads <= ids <= case["rows"] and bool(reads) == bool(ids) and (arm != "on" or reads == 0),
        "rank work",
    )
    merge = [row[k] for k in WORK[7:]]
    if arm == "adaptive":
        p.need(min(merge) >= 0 and merge[-1] in (0, 1), "merge counters")
    else:
        p.need(merge == [""] * 3, "nonadaptive merge")


def gate(settings, case, diags):
    failed = [a for a in ARMS if diags[a]["status"] != "ok"]
    if not failed:
        return "full", ARMS
    p.need(
        settings["standalone"] and case["eligible"] and failed == ["stock", "off"],
        "unexpected failure profile",
    )
    if case["oracle"] == "membership" and not all(diags[a]["witness"] for a in ARMS[2:]):
        return "excluded", ()
    return "partial", ARMS[2:]


def questions(panel, rows, pins):
    """Rebuild independent oracle pages. Only digests of observed pages are public."""
    cases = [x for x in rows if x["panel"] == panel]
    cells = {x["case"]: x for x in cases}
    conf = REG["templates"][panel]
    p.need(len(cases) == len(cells) == pins["cases"] and list(cells) == sorted(cells), "workload")
    generated = {name: oracle.question(name) for name in cells}
    p.need(p.digest(p.wire(generated)) == conf["prior_cases"], "different oracle workload")
    for name, row in cells.items():
        fresh = generated[name]
        expected = p.commitments(fresh["expected"])
        p.need(
            all(row[k] == fresh[k] for k in ("total", "offset", "limit", "oracle"))
            and row["eligible"] == int(fresh["eligibility"])
            and row["rows"] == expected["rows"],
            "query changed",
        )
        p.need(
            all(re.fullmatch("[0-9a-f]{64}", row[k + "_sha"]) for k in ("bag", "order")),
            "answer digests",
        )
        if row["oracle"] != "membership":
            p.need(row["bag_sha"] == expected["bag"], "bag disagreement")
        if row["oracle"] == "exact":
            p.need(row["order_sha"] == expected["order"], "sequence disagreement")
    return cells


def joint(panel, evidence, cells, diags, pins):
    """Validate the published witness summaries against role traces and page positions."""
    groups = defaultdict(dict)
    for (case, api), arms in diags.items():
        q = oracle.QUESTIONS[case]
        f = oracle.FAMILIES[q.family]
        required = f.same_star and {"a", "b"} <= set(q.projection)
        for arm, row in arms.items():
            p.need(bool(row["witness"]) == (required and row["status"] == "ok"), "missing role witness")
            if row["witness"]:
                groups[api, arm, case.split("-")[0]][case] = row
    for record in evidence:
        if record["panel"] != panel:
            continue
        rows = groups.pop((record["api"], record["arm"], record["family"]))
        p.need(record["cases"].split("|") == sorted(rows) and record["accepted"] == "a", "joint slices")
        ranks = set()
        observed = set()
        for name, row in rows.items():
            q = oracle.QUESTIONS[name]
            n = oracle.FAMILIES[q.family].degrees[0][0]
            for pos in range(q.offset, q.offset + cells[name]["rows"]):
                ranks.update(divmod(pos, n))
            if row["active"]:
                observed.add("ab"[row["page_first"]])
            p.need("a" in row["witness"], "incompatible role")
        p.need(
            record["observed"] == "".join(sorted(observed))
            and observed <= set(record["accepted"])
            and record["ranks"] == len(ranks),
            "joint rank summary",
        )
    p.need(
        not groups and sum(row["panel"] == panel for row in evidence) == pins["witness_groups"],
        "witness coverage",
    )


def evaluate(panel, data, pins):
    conf = REG["templates"][panel]
    cells = questions(panel, data["cases"], pins)
    jobs = p.schedule(cells, conf["modes"], conf["blocks"])
    p.need(
        p.digest(p.wire(jobs)) == pins["assignment"]
        and p.digest(p.wire(p.prior_jobs(jobs))) == conf["prior_jobs"],
        "assignment drift",
    )
    traces = iter(r for r in data["diagnostics"] if r["panel"] == panel)
    slots = (r for r in data["slots"] if r["panel"] == panel)
    calls = defaultdict(list)
    workers = defaultdict(list)
    diags = defaultdict(dict)
    status = Counter()
    for job, slot in zip(jobs, slots, strict=True):
        key = job["case"], job["mode"]
        arm = job["arm"]
        diagnostic = job["block"] < 0
        n = 1 if diagnostic else conf["calls"]
        status[slot["status"]] += n
        rows = timings(slot, job, n)
        if diagnostic:
            d = next(traces)
            trace(d, job, cells[job["case"]], slot)
            diags[key][arm] = d
        else:
            calls[key, arm].extend(rows)
            if rows:
                workers[key, arm].append(slot)
    p.need(next(traces, None) is None and dict(status) == pins["statuses"], "coverage")
    p.need(
        len(jobs) == pins["processes"]
        and sum(status.values()) == pins["calls"]
        and status["unissued"] == pins["blocked"] * conf["calls"]
        and status["ok"] == pins["api_comparisons"]
        and pins["complete"] == (len(status) == 1),
        "unaccounted outcomes",
    )
    joint(panel, data["witnesses"], cells, diags, pins)
    complete = []
    pairs = []
    counts = Counter()
    for key, diagnosis in diags.items():
        name, api = key
        case = cells[name]
        group, allowed = gate(conf, case, diagnosis)
        counts[group] += 1
        for arm in ARMS:
            d = diagnosis[arm]
            rows, procs = calls[key, arm], workers[key, arm]
            planned = conf["blocks"] * conf["calls"]
            credit = arm in allowed
            p.need(
                d["cohort"] == group
                and len(rows) == (planned if credit else 0)
                and len(procs) == (conf["blocks"] if credit else 0),
                "unbalanced cell",
            )
            complete.append(
                dict(
                    panel=panel,
                    case=name,
                    api=api,
                    arm=arm,
                    eligible=case["eligible"],
                    cohort=group,
                    planned=planned,
                    diagnosis=d,
                    calls=rows,
                    workers=procs,
                )
            )
        if group == "full":
            for base, trial in combinations(ARMS, 2):
                ratio = audit.paired(calls[key, trial], calls[key, base], conf["blocks"])
                p.need(
                    sum(t["candidate_first"] for t in ratio["parts"]) * 2 == conf["blocks"], "precedence"
                )
                pairs.append(
                    dict(
                        panel=panel,
                        case=name,
                        api=api,
                        eligible=case["eligible"],
                        trial=trial,
                        control=base,
                        ratio=ratio,
                    )
                )
    p.need(
        [counts[k] for k in ("full", "partial", "excluded")]
        == [pins[k] for k in ("matched", "partial", "excluded")],
        "gates",
    )
    return complete, pairs


def summary(pack):
    """Pool only the selected cases within an API, panel, cohort and arm."""
    calls = [c for member in pack for c in member["calls"]]
    workers = [t for member in pack for t in member["workers"]]
    metrics = audit.describe(calls, workers) if calls else {}
    result = dict(
        cases=len(pack),
        planned=sum(x["planned"] for x in pack),
        issued=len(calls),
        valid=len(calls),
        credited_cases=sum(bool(x["calls"]) for x in pack),
        diagnostic_memory=sum(x["diagnosis"]["status"] == "memory_limit" for x in pack),
    )
    for key in (
        "peak_rss_bytes",
        "median_rss_bytes",
        "scratch_sampled_peak_bytes",
        "worker_lifetime_qps",
        "startup_ns",
    ):
        result[key] = metrics.get(key, "")
    for period in ("all", "first", "repeat"):
        timing = metrics.get("latency", {}).get(period, {})
        for clock in ("api", "wall"):
            for key in ("p50_ns", "p95_ns", "p99_ns", "sequential_qps"):
                result[period + "_" + clock + "_" + key] = timing.get(clock, {}).get(key, "")
    return result


def grouped(rows, keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    for key, pack in groups.items():
        yield dict(zip(keys, key, strict=True)), pack


def work(pack):
    rows = [r["diagnosis"] for r in pack]
    active = [d for d in rows if d["active"] == 1]
    out = dict(
        requests=len(rows),
        activated=len(active),
        rank_used=sum(d["page_rank_reads"] > 0 for d in active),
    )
    for key in WORK[1:]:
        values = [d[key] for d in active if d[key] != ""]
        out[key] = sum(values) if values else ""
    return out


def paired_summary(pack):
    out = dict(cases=len(pack), blocks=sum(len(r["ratio"]["parts"]) for r in pack))
    for clock in ("api", "wall"):
        medians = [r["ratio"][clock]["median"] for r in pack]
        observed = [b[clock] for r in pack for b in r["ratio"]["parts"]]
        out.update(
            {
                clock + "_median_case": median(medians),
                clock + "_case_losses": sum(t > 1 for t in medians),
                clock + "_block_losses": sum(t > 1 for t in observed),
                clock + "_min_block": min(observed),
                clock + "_max_block": max(observed),
            }
        )
    return out


def render(data, pins):
    slots = []
    pairs = []
    for panel in PANELS:
        q, r = evaluate(panel, data, pins["panels"][panel])
        slots.extend(q)
        pairs.extend(r)
    for source in SOURCES:
        p.need(all(row["panel"] in PANELS for row in data[source]), "unexpected panel")
    by_arm = ("panel", "cohort", "api", "arm")
    by_pair = ("panel", "api", "trial", "control")
    arms = [dict(**key, **summary(pack)) for key, pack in grouped(slots, by_arm)]
    counters = [
        dict(**key, **work(pack)) for key, pack in grouped(slots, by_arm) if key["arm"] in p.FLAGS
    ]
    matched = [dict(**key, **paired_summary(pack)) for key, pack in grouped(pairs, by_pair)]
    per_case = [
        dict(**key, **summary(pack))
        for key, pack in grouped(slots, ("panel", "cohort", "case", "api", "arm", "eligible"))
    ]
    detail = []
    for pair in pairs:
        result = {k: v for k, v in pair.items() if k != "ratio"}
        for clock in ("api", "wall"):
            for k in ("median", "p50", "p95", "p99", "losses"):
                result[clock + "_" + k] = pair["ratio"][clock][k]
        detail.append(result)
    strata = [
        dict(**key, **paired_summary(pack))
        for key, pack in grouped(pairs, by_pair + ("eligible",))
        if key["panel"] == "small01"
    ]
    refusals = []
    failed = (s for s in data["slots"] if s["status"] == "memory_limit")
    for key, items in grouped(failed, ("panel", "api", "arm")):
        refusals.append(
            dict(
                **key,
                diagnostics=len(items),
                http_503=sum(s["http_error"] == 503 for s in items),
                peak_rss_bytes=max(s["rss"] for s in items),
                max_failure_wall_ns=max(int(s["wall_ns"]) for s in items),
                sampled_peak_bytes=max(s["sampled_bytes"] for s in items),
            )
        )
    return dict(
        arms=arms,
        work=counters,
        matched=matched,
        cases=per_case,
        contrasts=detail,
        small_strata=strata,
        refusals=refusals,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: replay.py NEW_RESULTS_DIRECTORY")
    pins = json.loads((HERE / "pins.json").read_bytes())
    write(Path(sys.argv[1]), render(load(HERE / "data"), pins))
