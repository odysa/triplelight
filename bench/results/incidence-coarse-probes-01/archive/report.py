"""Audit probe-level laws, then report paired footprints. No image or time inputs."""

import json
from collections import Counter, defaultdict
from fractions import Fraction

from schedule import partners, points, require, tier

NEGATIVE = {"member_absent", "member_hole", "count_miss", "count_empty", "star_past"}
ROLES = ("oracle", "seg", "coarse")
METRICS = ("bytes", "4096", "16384", "pread_calls")


def compact(data):
    return (
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def tsv(table):
    return "".join("\t".join(map(str, row)) + "\n" for row in table).encode()


def check_cost(cost):
    require(
        0 < cost["pread_calls"] <= 65536 and 0 < cost["bytes"] <= 32 << 20,
        "read budget",
    )
    require(
        sum(cost["by_region"].values()) == cost["bytes"]
        and min(cost["by_region"].values()) > 0,
        "region accounting",
    )
    small, large = cost["4096"]["distinct"], cost["16384"]["distinct"]
    require(0 < large <= small <= 4 * large and small <= cost["bytes"], "page ledger")
    for scale in (4096, 16384):
        page = cost[str(scale)]
        padded = scale * page["distinct"]
        require(
            page["padded_bytes"] == padded
            and padded - scale < page["file_bytes"] <= padded,
            "page ceiling",
        )


def roster(row, records, partner):
    pick, pso, pos = points(row)
    operations = [x["op"] for x in records]
    expected = ["pso"] * len(pso) + ["pos"] * len(pos)
    expected += [
        "rank_before",
        "rank_after",
        "select",
        "uniform_select",
        "member_hit",
        "member_absent",
    ]
    if "member_hole" in operations:
        require(row["g"] > 1, "singleton hole")
        expected.append("member_hole")
    expected += [
        "count_hit",
        "count_miss" if row["g"] > 1 else "count_empty",
        "star_hit",
        "star_past",
    ]
    if partner is not None:
        expected.append(
            "cross_unresolved" if "cross_unresolved" in operations else "cross_hit"
        )
    require(
        expected == operations
        and [r["args"] for r in records[: len(pso + pos)]] == [[i] for i in pso + pos],
        "request roster",
    )
    lookup = {r["op"]: r for r in records}
    require(
        lookup["rank_before"]["args"][1] == pick
        and lookup["rank_after"]["args"][1] == pick + 1,
        "rank positions",
    )
    return pick


def laws(row, records, pick):
    """Additional algebraic checks beyond equality with the source decoder."""
    args = {r["op"]: r["args"] for r in records}
    values = {r["op"]: r["oracle"]["value"] for r in records}
    target = next(
        r["oracle"]["value"]
        for r in records
        if r["op"] == "pso" and r["args"] == [pick]
    )
    s, p, o = target
    require(
        p == row["p"] and args["member_hit"] == [s, o] and values["member_hit"] is True,
        "hit",
    )
    for key in ("member_absent", "member_hole"):
        if key in values:
            require(args[key][0] == s and values[key] is False, "miss")
    x = args["rank_before"][0]
    rank = values["rank_before"]
    require(
        0 <= x < row["g"]
        and args["rank_after"][0] == x
        and values["rank_after"] == rank + 1
        and args["select"] == [x, rank]
        and values["select"] == pick,
        "rank/select",
    )
    for op in ("count_hit", "count_empty", "count_miss"):
        if op not in values:
            continue
        center, lo, hi = args[op]
        require(center == o and 0 <= lo <= hi <= row["n"] and hi - lo <= 127, "window")
        if op == "count_hit":
            require(lo <= pick < hi and 1 <= values[op] <= hi - lo, "positive count")
        else:
            require(
                (hi == lo) == (op == "count_empty") and values[op] == 0, "zero count"
            )
    hit = values["star_hit"]
    total = hit["count"]
    require(
        total > 0
        and total % values["count_hit"] == 0
        and hit["answer"][1] == o
        and args["star_hit"] == [*args["count_hit"], total - 1]
        and args["star_past"] == [*args["count_hit"], total]
        and values["star_past"] == dict(count=total, answer=None),
        "incoming-star boundary",
    )
    if "cross_hit" in values:
        cross = values["cross_hit"]
        require(
            cross["count"] > 0
            and cross["answer"][1] == args["cross_hit"][0]
            and args["cross_hit"][3] == cross["count"] // 2,
            "cross predicate center",
        )


def metric(record, arm, key):
    cost = record[arm]["cost"]
    return cost[key] if key in ("bytes", "pread_calls") else cost[key]["distinct"]


def ranges(series):
    values = sorted(series)
    n = len(values)
    return [values[0], values[(n - 1) // 2], values[(95 * n - 1) // 100], values[-1]]


def ratio(x):
    return f"{float(x):.6f}"


def paired(members, key):
    """Only complete three-way matches enter numerical summaries."""
    base = [metric(r, "seg", key) for i, j, r in members]
    new = [metric(r, "coarse", key) for i, j, r in members]
    factors = [Fraction(x, y) for x, y in zip(new, base, strict=True)]
    i, j, record = members[factors.index(max(factors))]
    return [
        len(base),
        sum(base),
        sum(new),
        *ranges(base),
        *ranges(new),
        ratio(Fraction(sum(new), sum(base))),
        *map(ratio, ranges(factors)),
        sum(f < 1 for f in factors),
        sum(f == 1 for f in factors),
        sum(f > 1 for f in factors),
        i,
        j,
        record["op"],
    ]


def tables(groups):
    header = (
        "scope mode op unit n seg_sum coarse_sum seg_min seg_p50 seg_p95 seg_max "
        "coarse_min coarse_p50 coarse_p95 coarse_max pooled_x min_x p50_x p95_x max_x "
        "smaller equal larger worst_frame worst_request worst_op"
    ).split()
    table = [header]
    for names, members in sorted(groups.items()):
        for key in METRICS:
            table.append([*names, key, *paired(members, key)])
    return tsv(table)


def regions(groups):
    """Keep fixed metadata apart from repeated group/block and field fetches."""
    columns = "directory headers axes histogram walk samples main tail".split()
    rows = [
        [
            "scope",
            "mode",
            "op",
            "role",
            "requests",
            "bytes",
            "payload",
            "max_payload",
            *columns,
        ]
    ]
    for keys, members in sorted(groups.items()):
        for role in ("seg", "coarse"):
            totals = Counter()
            payload = []
            for _, _, request in members:
                cost = request[role]["cost"]
                parts = cost["by_region"]
                require(parts.keys() <= set(columns), "unknown read region")
                totals.update(parts)
                payload.append(cost["bytes"] - parts["directory"] - parts["headers"])
            rows.append(
                [
                    *keys,
                    role,
                    len(members),
                    sum(totals.values()),
                    sum(payload),
                    max(payload),
                    *[totals[k] for k in columns],
                ]
            )
    return tsv(rows)


def analyze(rows, ledger, tiny):
    partners_by_id = partners(rows, tiny)
    frames = [
        (
            "i p mode tier cohort n g requests negative matches failed seg_bytes coarse_bytes "
            "max_coarse_bytes max_coarse_4k max_coarse_16k larger_bytes prepared_bytes"
        ).split()
    ]
    groups = defaultdict(list)
    counts = Counter()
    modes = Counter()
    failures = []
    for row, d in zip(rows, ledger, strict=True):
        i, mode = row["i"], row["mode"]
        partner = partners_by_id.get(i)
        require(d["i"] == i and d["partner"] == partner, "frame roster")
        if "error" in d:
            counts["unprepared"] += 1
            failures.append([i, None, d["error"]])
            frames.append(
                [
                    i,
                    row["p"],
                    mode,
                    tier(row),
                    row["cohort"],
                    row["n"],
                    row["g"],
                    *(["NA"] * 10),
                ]
            )
            continue
        records = d["records"]
        check_cost(d["prepared"])
        pick = roster(row, records, partner)
        matches = []
        negatives = 0
        for j, r in enumerate(records):
            op = r["op"]
            counts["requests"] += 1
            negatives += int(op in NEGATIVE)
            counts["cross_unresolved"] += int(op == "cross_unresolved")
            if any("value" not in r[k] for k in ROLES):
                failures.append([i, j, "rejected"])
                continue
            for k in ROLES:
                check_cost(r[k]["cost"])
            if len({compact(r[k]["value"]) for k in ROLES}) != 1:
                failures.append([i, j, "answer disagreement"])
                continue
            matches.append((i, j, r))
        failed = len(records) - len(matches)
        if not failed:
            try:
                laws(row, records, pick)
            except (ValueError, TypeError, IndexError, KeyError) as exc:
                failures.append(
                    [i, None, "law " + type(exc).__name__ + " " + str(exc)[:100]]
                )
                failed = len(records)
                matches = []
        counts.update(
            matches=len(matches),
            failed=failed,
            negative=negatives,
            prepared_bytes=d["prepared"]["bytes"],
        )
        modes[mode] += 1
        scope = (
            "stress" if row["cohort"] in ("largest", "group", "pair") else row["cohort"]
        )
        for member in matches:
            op = member[2]["op"]
            for key in [
                ("all", "*", "*"),
                ("all", mode, "*"),
                ("all", mode, op),
                (scope, mode, "*"),
            ]:
                groups[key].append(member)

        def values(arm, key):
            return [metric(r, arm, key) for _, _, r in matches]

        base, new = values("seg", "bytes"), values("coarse", "bytes")
        frames.append(
            [
                i,
                row["p"],
                mode,
                tier(row),
                row["cohort"],
                row["n"],
                row["g"],
                len(records),
                negatives,
                len(matches),
                failed,
                sum(base),
                sum(new),
                max(new, default=0),
                max(values("coarse", "4096"), default=0),
                max(values("coarse", "16384"), default=0),
                sum(a > b for a, b in zip(new, base, strict=True)),
                d["prepared"]["bytes"],
            ]
        )
    status = dict(
        passed=not failures,
        frames=len(rows),
        prepared_by_mode=modes,
        counts=counts,
        failures=failures,
    )
    return status, {
        "frames.tsv": tsv(frames),
        "footprints.tsv": tables(groups),
        "regions.tsv": regions(groups),
    }
