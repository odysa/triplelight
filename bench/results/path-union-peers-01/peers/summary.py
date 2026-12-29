"""Rebuild all six paired contrasts and check the original two interpreter reports."""

from collections import defaultdict
from decimal import Decimal
from math import exp, log, fsum, isclose

from evidence import check, p, RUNS

ARMS = "SUAO"
PAIRS = ("OA", "SA", "UA", "SU", "OS", "OU")
BLOCKS = range(1, 13)
LABELS = sorted(p.TIMED)
ROWS = [(g, phase) for g in p.PROFILES for phase in ("first", "repeat")]
CELLS = [(g, api, phase) for g, phase in ROWS for api in ("http", "owned")]


def q(values):
    order = sorted(values)
    return [order[(k * len(order) + 99) // 100 - 1] for k in (50, 95, 99)]


def gm(values):
    return exp(fsum(log(v) for v in values) / len(values))


def compare(actual, reported):
    if type(actual) is float:
        check(isclose(actual, reported, rel_tol=1e-13, abs_tol=0), "producer estimate")
    elif isinstance(actual, dict):
        check(actual.keys() == reported.keys(), "producer fields")
        for key, row in actual.items():
            compare(row, reported[key])
    elif isinstance(actual, list):
        for a, b in zip(actual, reported, strict=True):
            compare(a, b)
    else:
        check(actual == reported, "producer counts")


def paired(left, right):
    check(len(left) == len(right) == 12, "matched blocks")
    ratios = [a / b for a, b in zip(left, right, strict=True)]
    return dict(
        time_ratio=sum(left) / sum(right),
        blocks=ratios,
        block_gm=gm(ratios),
        block_wins=sum(r > 1 for r in ratios),
        leave_one_block=[gm(ratios[:i] + ratios[i + 1 :]) for i in range(12)],
    )


def chart_table(header, rows):
    lines = [header.replace(" ", "\t")]
    for row in rows:
        check(len(row) == len(header.split()), "TSV width")
        lines.append("\t".join(f"{x:.8f}" if type(x) is float else str(x) for x in row))
    return "\n".join(lines) + "\n"


def setup(campaigns):
    for key, campaign in zip(RUNS, campaigns, strict=True):
        for stage in campaign["prepared"]["stages"]:
            proc = stage["cost"]
            triples = {"small": 835, "expanded": 6547}[stage["label"]]
            rate = triples * 1e9 / stage["elapsed"] if stage["action"] in ("build-disk", "load") else "-"
            yield (
                key,
                stage["label"],
                stage["engine"],
                stage["action"],
                stage["elapsed"],
                proc["user_s"],
                proc["sys_s"],
                proc["rss"],
                stage["bytes"],
                triples,
                rate,
                proc["code"],
            )


def observed(timed):
    workers = defaultdict(list)
    samples = defaultdict(dict)
    for item in timed["workers"]:
        receipt = item["receipt"]
        job = receipt["job"]
        proc = receipt["proc"]
        enter = item["launch"]["enter"]
        if job["api"] == "http":
            opening = item["ready"] - enter
        else:
            check(item["open"].endswith("ms"), "owned opening unit")
            opening = int(Decimal(item["open"][:-2]) * 1000000)
        elapsed = proc["done"] - enter
        check(0 < opening < elapsed, "opening duration")
        workers[job["profile"], job["api"], job["arm"]].append(
            (elapsed, proc["rss"], opening, receipt["copy_ns"])
        )
        for row in receipt["rows"]:
            if row["status"] == "gate":
                continue
            key = job["block"], job["arm"], row["name"]
            obs = samples[job["profile"], job["api"], row["phase"]]
            check(key not in obs and row["status"] == "match" and row["arq_exact"], "timed answer")
            obs[key] = row["native_ns"]
    check(set(samples) == set(CELLS) and len(workers) == 16, "measurement cells")
    return workers, samples


def cell(obs):
    check(len(obs) == 12 * 4 * 11, "balanced calls")
    totals = {}
    latency = {}
    rows = []
    for arm in ARMS:
        totals[arm] = [sum(obs[b, arm, k] for k in LABELS) for b in BLOCKS]
        for label in ["all", *LABELS]:
            calls = [obs[b, arm, k] for b in BLOCKS for k in LABELS if label in ("all", k)]
            lat = dict(latency_ns=q(calls), serial_qps=1e9 * len(calls) / sum(calls))
            rows.append((label, arm, len(calls), sum(calls), *lat["latency_ns"], lat["serial_qps"]))
            if label == "all":
                latency[arm] = lat
    contrast = {}
    for pair in PAIRS:
        a, b = pair
        overall = paired(totals[a], totals[b])
        per = {
            label: paired([obs[i, a, label] for i in BLOCKS], [obs[i, b, label] for i in BLOCKS])
            for label in LABELS
        }
        values = [x["block_gm"] for x in per.values()]
        contrast[pair] = dict(
            overall,
            label_gm=gm(values),
            label_wins=sum(x > 1 for x in values),
            worst=min(per, key=lambda k: per[k]["block_gm"]),
            labels=per,
        )
    return totals, rows, dict(comparison=contrast, q=latency)


def rebuild(campaigns, coverage, ref):
    workers, samples = observed(campaigns[-1]["phases"][-1])
    peaks = []
    processes = {}
    for key, measure in sorted(workers.items()):
        check(len(measure) == 12, "workers per arm")
        processes["/".join(key)] = [[m[0], m[1]] for m in measure]
        peaks.append(
            (
                *key,
                12,
                *(x for group in zip(*measure, strict=True) for x in q(group)),
                max(r[1] for r in measure),
            )
        )
    compare(processes, ref["processes"])
    blocks, latencies, contrasts, labels = [], [], [], []
    panels = {}
    for key in CELLS:
        totals, rows, panel = cell(samples[key])
        panels[key] = panel
        compare(panel, ref["stages"]["/".join(key)])
        latencies.extend((*key, *r) for r in rows)
        for b in BLOCKS:
            blocks.append((*key, b, *(totals[a][b - 1] for a in ARMS)))
        for pair, x in panel["comparison"].items():
            drop = x["leave_one_block"]
            worst = x["worst"]
            contrasts.append(
                (
                    *key,
                    pair,
                    x["block_gm"],
                    x["block_wins"],
                    min(x["blocks"]),
                    max(x["blocks"]),
                    min(drop),
                    max(drop),
                    x["time_ratio"],
                    x["label_gm"],
                    x["label_wins"],
                    worst,
                    x["labels"][worst]["block_gm"],
                )
            )
        for label in LABELS:
            labels.append(
                (*key, label, *(panel["comparison"][c]["labels"][label]["block_gm"] for c in PAIRS))
            )
    check(len(panels) == len(ref["stages"]), "reported cells")
    head = "graph api pass "
    tables = {
        "coverage.tsv": chart_table(
            "attempt stage workers assigned verified gates answers arq_exact legal_slice markers quarantined unissued_in_worker blocked_after_stop",
            coverage,
        ),
        "setup.tsv": chart_table(
            "attempt graph engine action elapsed_ns user_s kernel_s rss_bytes store_bytes input_triples input_triples_per_s exit_code",
            setup(campaigns),
        ),
        "workers.tsv": chart_table(
            "graph api arm n "
            + " ".join(
                f"{x}_p{i}"
                for x in ("elapsed_ns", "rss_bytes", "ready_ns", "copy_ns")
                for i in (50, 95, 99)
            )
            + " rss_max",
            peaks,
        ),
        "blocks.tsv": chart_table(head + "block S_ns U_ns A_ns O_ns", blocks),
        "latency.tsv": chart_table(head + "label arm n sum_ns p50_ns p95_ns p99_ns serial_qps", latencies),
        "labels.tsv": chart_table(head + "label " + " ".join(PAIRS), labels),
        "contrasts.tsv": chart_table(
            head
            + "pair paired_gm block_wins min_block max_block min_leave_one max_leave_one pooled_ratio label_gm label_wins worst_label worst_gm",
            contrasts,
        ),
    }
    return tables, panels
