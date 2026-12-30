"""Validate native rank-reader observations and compare whole rounds."""

from collections import Counter
from itertools import permutations
from statistics import median

from evidence import BASES, CASES, RANK, json_read, read_csv, require, stats
from paired import groups, one

METRICS = (
    "open_ns",
    "view_ns",
    "first_page_ns",
    "middle_page_ns",
    "seven_pages_ns",
    "view_seven_ns",
    "open_view_first_ns",
    "open_view_seven_ns",
    "wall_ns",
    "middle_batch_rows",
    "total_batch_rows",
    "max_rss_bytes",
    "temporary_peak_sampled_bytes",
)


def check_rank(q, case):
    counters = (
        "blocks",
        "intervals",
        "lookups",
        "requested_ids",
        "logical_ids",
        "span_probes",
        "accepted_spans",
        "grouped_centers",
    )
    strategy = q["strategy"]
    if strategy == "pages":
        require(all(q[k] == "" for k in counters), "Prefix reader reported rank counters")
        return
    blocks, intervals, lookups, asked, logical, probes, spans, centers = (int(q[k]) for k in counters)
    n = int(q["rows"])
    merged = case["predicates"][0] == case["predicates"][1] and strategy in RANK[2:]
    remaining = blocks * (1 if merged else 2) - centers
    require(0 <= blocks <= n and 0 <= spans <= probes <= 2, "Block or span count")
    require(
        (not probes or strategy == "pages-adaptive")
        and (bool(centers) == bool(spans))
        and 3 * spans <= centers
        and remaining >= 0,
        "Grouped centers",
    )
    require(
        lookups == remaining + 2 * probes and remaining + spans <= intervals <= 3 * blocks,
        "Rank interval counters",
    )
    require(
        0 <= asked == int(q["batch_rows"]) <= logical <= 2 * n and bool(n) == bool(asked),
        "Demand bounds",
    )
    require(merged or logical == asked, "Coalescing outside shared role")


def check_cost(r, observations, c):
    obs = sorted(observations, key=lambda q: int(q["index"]))
    require(len(obs) == len(c["offsets"]) == 7, "Seven requests")
    for i, q in enumerate(obs):
        width = min(127, max(0, c["count"] - c["offsets"][i]))
        require(
            [int(q[k]) for k in ("index", "offset", "limit", "rows")]
            == [i, c["offsets"][i], 127, width],
            "Page selection",
        )
        require(
            q["sha256"] == c["pages"][i]["sha256"] and width * 24 == c["pages"][i]["bytes"],
            "Page digest",
        )
        for k in ("case", "arm", "round", "strategy", "position", "open_ns", "view_ns"):
            require(q[k] == r[k], "Page process identity")
        require(int(q["page_ns"]) >= 0 and int(q["batch_rows"]) >= 0, "Negative page statistic")
        check_rank(q, c)
    opening, view = int(r["open_ns"]), int(r["view_ns"])
    total = sum(int(q["page_ns"]) for q in obs)
    first = int(obs[0]["page_ns"])
    require(
        total == int(r["seven_pages_ns"])
        and opening + view + first == int(r["open_view_first_ns"])
        and opening + view + total == int(r["open_view_seven_ns"]),
        "Rank query components",
    )
    require(int(r["wall_ns"]) >= opening + view + total, "Process clock")
    return dict(
        r,
        middle_page_ns=int(obs[3]["page_ns"]),
        first_page_ns=first,
        view_seven_ns=view + total,
        middle_batch_rows=int(obs[3]["batch_rows"]),
        total_batch_rows=sum(int(q["batch_rows"]) for q in obs),
    )


def matches(pages, quartets):
    keys = ("case", "arm", "round", "index", "offset", "rows")
    actual = groups(pages, *keys, "strategy")
    require(len(quartets) * len(RANK) == len(pages), "Quartet count")
    seen = set()
    for quartet in quartets:
        key = tuple(quartet[k] for k in keys)
        require(key not in seen, "Duplicate quartet")
        seen.add(key)
        for mode in RANK:
            page = one(actual, *key, mode)
            for metric in ("batch_rows", "page_ns", "lookups"):
                q = mode + "_" + metric
                if q in quartet:
                    require(page.get(metric, "") == quartet[q], "Quartet mismatch")


def check_schedule(entries):
    by_run = groups(entries, "case", "arm", "round")
    rounds = sorted({x["round"] for x in entries}, key=int)
    require(len(rounds) == len(RANK) == 4 and len(by_run) == 16, "Williams run count")
    for case in CASES:
        for arm in BASES:
            adjacent = Counter()
            placed = Counter()
            for r in rounds:
                block = sorted(by_run[case, arm, r], key=lambda z: int(z["position"]))
                require([int(z["position"]) for z in block] == [1, 2, 3, 4], "Missing position")
                sequence = [z["strategy"] for z in block]
                require(sorted(sequence) == sorted(RANK), "Missing strategy")
                adjacent.update(zip(sequence, sequence[1:]))
                placed.update(enumerate(sequence))
            require(len(placed) == 16 and set(placed.values()) == {1}, "Position imbalance")
            require(adjacent == Counter(permutations(RANK, 2)), "Predecessor imbalance")
    return rounds


def check(root, original, claims):
    plan = json_read(root / "plan.json")
    qa = json_read(root / "qa.json")
    require(plan["cases"] == original["cases"], "Rank workload mismatch")
    require(plan["design"] == "williams" and not plan["trace"] and not qa["trace"], "Rank design")
    require(qa["inputs_and_boot_intact"] and qa["complete"], "Rank integrity")
    controls = groups(claims, "case", "arm")
    for case in CASES:
        for arm in BASES:
            hashes = [
                {"bytes": int(r["bytes"]), "sha256": r["image_sha256"]} for r in controls[case, arm]
            ]
            require(
                hashes and all(x == plan["images"][case + "-" + arm] for x in hashes),
                "Attached native files",
            )
    raw = read_csv(root / "processes.csv")
    calls = read_csv(root / "pages.csv")
    quartets = read_csv(root / "matched.csv")
    require(qa["statuses"] == {"ok": len(raw)} and len(plan["jobs"]) == len(raw), "Rank process count")
    require(
        len(calls) == len(raw) * 7 == qa["page_calls"] and len(quartets) == qa["matched_quartets"],
        "Rank page count",
    )
    matches(calls, quartets)
    requests = groups(calls, "directory")
    entries = []
    for job, proc in zip(plan["jobs"], raw, strict=True):
        require(all(str(v) == proc[k] for k, v in job.items()), "Rank schedule")
        require(proc["status"] == "ok" and int(proc["exit_code"]) == 0, "Rank execution")
        entries.append(check_cost(proc, requests[proc["directory"],], plan["cases"][proc["case"]]))
    rounds = check_schedule(entries)
    return entries, rounds


def compare(entries, rounds):
    by_mode = groups(entries, "case", "arm", "strategy", "round")
    for case in CASES:
        for arm in BASES:
            for metric in METRICS:
                by_arm = {m: [int(one(by_mode, case, arm, m, i)[metric]) for i in rounds] for m in RANK}
                for mode in RANK[1:]:
                    yield dict(
                        case=case,
                        arm=arm,
                        treatment=mode,
                        reference="pages",
                        metric=metric,
                        **stats(by_arm[mode], by_arm["pages"]),
                    )


def marginal(entries):
    for (case, arm, mode), runs in sorted(groups(entries, "case", "arm", "strategy").items()):
        measures = {k: median(int(r[k]) for r in runs) for k in METRICS}
        yield dict(case=case, arm=arm, strategy=mode, n=len(runs), **measures)
