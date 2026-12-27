"""Validate the anonymized clocks, expected integer answers and layout prices."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
import json
import re


LAYOUTS = ("shared", "standalone", "pages", "grouped")
ROWS = 9_720_000
N = 4_542
BLOCKS = range(8)
ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")
END = 2**64 - 1
OPS = {
    "seek": 600,
    "scan": 600,
    "prefix0": 6,
    "prefix1": 600,
    "prefix2": 600,
    "prefix3": 600,
    "at": 192,
    "lower": 192,
    "intersection": 1_152,
}
FAMILIES = {
    "five filters": (0, 4, 2, 5, 5),
    "nested labels": (1, 3),
    "wide postings": (2, 4),
    "two targets": (5, 5),
    "seven filters": (0, 1, 2, 3, 4, 5, 5),
    "conflict": (0, 1, 1),
    "absent label": (2, 5),
    "advisor then type": (0, 7),
    "residual then advisor": (6, 0),
    "type then advisor": (7, 0),
    "duplicate filter": (0, 0),
    "different leaf": (1, 3),
}
SCHEDULE = ("ABDC", "BCAD", "CDBA", "DACB", "CDBA", "ABDC", "DACB", "BCAD")
PROCESS = (
    "layout block position index_bytes retained_bytes query_wall_ns query_user_ns "
    "query_system_ns query_peak_rss query_major query_minor read_ns validate_ns "
    "drop_ns sweep0_ns sweep1_ns sweep2_ns sweep3_ns first_calls warm_calls "
    "sweep_calls checked_answers memory_wall_ns memory_user_ns memory_system_ns "
    "memory_peak_rss memory_major memory_minor rss_base rss_raw rss_both rss_live"
)


def require(value, message):
    if not value:
        raise ValueError(message)


def integer(s):
    require(s.isascii() and s.isdecimal() and str(int(s)) == s, "expected unsigned integer")
    number = int(s)
    require(number <= END, "outside 64-bit field")
    return number


def table(path, fields):
    with path.open(newline="", encoding="ascii") as f:
        items = csv.reader(f, strict=True)
        require(next(items, []) == fields, "wrong header in " + path.name)
        for row in items:
            require(len(row) == len(fields), "wrong column count in " + path.name)
            yield row


def catalog(directory):
    source = json.loads((directory / "lineage.json").read_bytes())
    layout = json.loads((directory / "ledger.json").read_bytes())["trials"]["observed"]["layouts"]
    require(source["ranks"]["rows"] == ROWS, "different population")
    shared = (source["historical"]["dictionary_bytes"], source["ranks"]["lift_bytes"])
    require(shared == (14_585_454, 48), "different common storage")
    common = sum(shared)
    items = {}
    for key, name in zip(("fused", "single", "pages", "group"), LAYOUTS, strict=True):
        arm = layout[key]
        require(arm["wire"] + common == arm["with_dictionary_and_lifts"], "wire accounting")
        require(sum(arm["by_kind"].values()) == ROWS, "incomplete layout")
        items[name] = arm["wire"], arm["resident"], arm["with_dictionary_and_lifts"]
    counts = [row["rows"] for row in source["ordered"]]
    require(len(counts) == 8 and sum(counts) == ROWS, "wrong predicate support")
    return items, counts, source["ranks"]["terms"]


def request(operation, axis, family, args, gold):
    """Return answer presence where it is defined in this panel."""
    require(operation in OPS, "unknown operation")
    if operation == "intersection":
        require(axis == "S" and len(args) >= 6 and len(args) % 2 == 0, "invalid filters")
        label, extent = family.rsplit(" ", 1)
        require(label in FAMILIES and tuple(args[2::2]) == FAMILIES[label], "wrong filter order")
        lo, hi = args[:2]
        require(hi > lo and len(gold) == 1 and gold[0] <= min(hi - lo, ROWS), "bad count")
        require(
            extent
            == ("full" if hi == END and lo == 0 else "point" if hi == lo + 1 else "neighborhood"),
            "range mismatch",
        )
        return bool(gold[0])
    if operation in ("at", "lower"):
        require(
            axis in ("SO", "OS") and len(args) == (2 if operation == "at" else 3),
            "bad local arguments",
        )
        require(args[0] < 8 and family == f"role {args[0]} direct", "wrong local role")
        require(len(gold) == (2 if operation == "at" else 1), "bad local answer")
        return None
    require(axis in ORDERS and len(args) == 3, "bad global target")
    if operation == "prefix0":
        require(family == "empty" and not any(args) and gold == [ROWS], "empty prefix")
    else:
        require(
            re.fullmatch(r"sentinel|role [0-7] (?:anchor|perturbation)", family),
            "unexpected target family",
        )
    if operation in ("seek", "scan"):
        require(
            len(gold) % 3 == 0 and len(gold) <= (3 if operation == "seek" else 51),
            "bad result width",
        )
        rows = [gold[k : k + 3] for k in range(0, len(gold), 3)]
        require(
            not rows or (rows[0] >= args and all(x < y for x, y in zip(rows, rows[1:]))),
            "unordered answer",
        )
        if family.endswith(" anchor"):
            require(rows and rows[0] == args, "anchor missing")
        return bool(rows)
    require(
        len(gold) == 1 and gold[0] <= (1 if operation == "prefix3" else ROWS), "bad prefix count"
    )
    return bool(gold[0])


def observed_answers(probes, counts, terms):
    """Cross-check answers against facts revealed anywhere in the panel.

    The observed rows are a subset of the graph. Omitting a known row from a
    scan is a contradiction. Consistency cannot establish completeness.
    """
    facts = set()
    targets = defaultdict(Counter)
    ordinary = ("seek", "scan", "prefix1", "prefix2", "prefix3")
    for op, order, args, result in probes:
        if op == "scan":
            for j in range(0, len(result), 3):
                facts.add(tuple(result[j + order.index(k)] for k in "SPO"))
        if op in ordinary:
            targets[op][order, tuple(args)] += 1
    require(all(targets[op] == targets["scan"] for op in ordinary), "probe targets differ")
    labels = sorted({p for _, p, _ in facts})
    require(len(labels) == len(counts), "incomplete predicate support")
    for op, order, args, result in probes:
        if op == "at":
            role, position = args
            require(position < counts[role], "ordinal outside role")
            facts.add((result[order.index("S")], labels[role], result[order.index("O")]))
    require(all(1 <= min(t) and max(t) <= terms for t in facts), "invalid rank")
    postings = defaultdict(set)
    pairs = defaultdict(list)
    for s, p, o in facts:
        role = labels.index(p)
        postings[role, o].add(s)
        pairs[role, "SO"].append((s, o))
        pairs[role, "OS"].append((o, s))
    for values in pairs.values():
        values.sort()
    rank_offsets = defaultdict(dict)
    index = {axis: sorted(tuple(t["SPO".index(k)] for k in axis) for t in facts) for axis in ORDERS}
    for op, order, args, result in probes:
        if op == "intersection":
            lo, hi = args[:2]
            sets = [postings[p, o] for p, o in zip(args[2::2], args[3::2], strict=True)]
            witnesses = set.intersection(*sets)
            require(sum(lo <= s < hi for s in witnesses) <= result[0], "missing subject")
        elif op in ("at", "lower"):
            role = args[0]
            target = tuple(result if op == "at" else args[1:])
            pos = args[1] if op == "at" else result[0]
            known = pairs[role, order]
            before = bisect_left(known, target)
            unknown = counts[role] - len(known)
            require(before <= pos <= before + unknown, "local position contradicts known facts")
            offsets = rank_offsets[role, order]
            offset = pos - before
            require(offsets.setdefault(target, offset) == offset, "lower and ordinal disagree")
        elif op in ("seek", "scan"):
            known = index[order]
            start = bisect_left(known, tuple(args))
            observed = known[start : start + (1 if op == "seek" else 17)]
            require(
                [v for row in observed for v in row] == result, "global answer skips a known row"
            )
        else:
            keys = index[order]
            target = tuple(args[: int(op[-1])])
            n = bisect_right(keys, target + (END,)) - bisect_left(keys, target)
            require(n <= result[0], "prefix misses a known row")
            if op == "prefix3":
                require(n == result[0], "membership disagrees with seek")
    # A rank difference counts the observed keys between two targets plus
    # an unknown nonnegative contribution. That cumulative offset can only rise.
    for points in rank_offsets.values():
        gaps = [points[t] for t in sorted(points)]
        require(gaps == sorted(gaps), "inconsistent local rank differences")
    return len(facts)


def workload(directory, counts, terms):
    probes = []
    panel = defaultdict(list)
    cases = []
    identities = {"ordered": defaultdict(list), "commuted": defaultdict(list)}
    verified = {}
    header = "id operation order family arguments expected".split()
    for j, (number, op, axis, family, inputs, result) in enumerate(
        table(directory / "requests.csv", header)
    ):
        require(integer(number) == j, "missing or repeated request")
        args = list(map(integer, inputs.split()))
        gold = list(map(integer, result.split()))
        hit = request(op, axis, family, args, gold)
        cases.append((op, axis, family, hit))
        probes.append((op, axis, args, gold))
        effective = args[: int(op[-1])] if op.startswith("prefix") else args
        identities["ordered"][op, axis, tuple(effective)].append(j)
        if op == "intersection":
            filters = sorted(zip(args[2::2], args[3::2], strict=True))
            effective = args[:2] + [v for pair in filters for v in pair]
        key = op, axis, tuple(effective)
        require(verified.setdefault(key, gold) == gold, "inconsistent repeated expected answer")
        identities["commuted"][key].append(j)
        panel["all"].append(j)
        panel["op/" + op].append(j)
        panel["order/" + op + "/" + axis].append(j)
        panel["family/" + op + "/" + family].append(j)
        if hit is not None:
            panel["presence/" + op + "/" + str(int(hit))].append(j)
    require(len(cases) == N and Counter(c[0] for c in cases) == OPS, "operation census")
    require(len(panel) == 202, "stratum count")
    for op, count in OPS.items():
        axes = ("S",) if op == "intersection" else ("SO", "OS") if op in ("at", "lower") else ORDERS
        for order in axes:
            require(
                len(panel.get("order/" + op + "/" + order, ())) * len(axes) == count, "axis census"
            )
    for family in FAMILIES:
        for extent in ("full", "point", "neighborhood"):
            group = panel.get(f"family/intersection/{family} {extent}", ())
            require(len(group) == 32, "intersection coverage")
    for op in ("seek", "scan", "prefix1", "prefix2", "prefix3"):
        require(len(panel.get("family/" + op + "/sentinel", ())) == 24, "sentinel count")
        for k in range(8):
            for family in ("anchor", "perturbation"):
                key = f"family/{op}/role {k} {family}"
                require(len(panel.get(key, ())) == 36, "role target count")
    observed = observed_answers(probes, counts, terms)
    return cases, dict(panel), {k: list(v.values()) for k, v in identities.items()}, observed


def preflight(directory):
    fields = "layout verified same_body fallback ordinals ranks conflicts leaps".split()
    rows = {}
    for arm, *raw in table(directory / "preflight.csv", fields):
        require(arm in LAYOUTS and arm not in rows, "duplicate or unknown preflight")
        record = dict(zip(fields[1:], map(integer, raw), strict=True))
        require(
            record["verified"] == N
            and record["same_body"] + record["fallback"] == OPS["intersection"],
            "partial preflight",
        )
        rows[arm] = record
    require(len(rows) == 4, "missing preflight")
    return rows


def intersections(directory, cases, totals):
    fields = "layout id same_body fallback ordinals ranks conflicts leaps".split()
    paths = {}
    sums = {a: Counter() for a in LAYOUTS}
    for layout, number, *row in table(directory / "intersections.csv", fields):
        i = integer(number)
        require(layout in LAYOUTS and i < N and cases[i][0] == "intersection", "unexpected filter")
        require((layout, i) not in paths, "duplicate intersection")
        record = dict(zip(fields[2:], map(integer, row), strict=True))
        require(record["same_body"] + record["fallback"] == 1, "ambiguous path")
        if record["fallback"]:
            require(
                record["leaps"] > 0
                and not any(record[k] for k in ("ordinals", "ranks", "conflicts")),
                "wrong fallback counters",
            )
        else:
            require(record["leaps"] == 0, "unexpected posting step")
        paths[layout, i] = record
        sums[layout].update(record)
    require(len(paths) == len(LAYOUTS) * OPS["intersection"], "missing intersection")
    for layout in LAYOUTS:
        require(all(sums[layout][f] == totals[layout][f] for f in fields[2:]), "counter mismatch")
    return paths


def validate_process(record, layout, storage):
    r = record
    b, p = r["block"], r["position"]
    require(layout in LAYOUTS and b in BLOCKS and p in range(4), "missing position")
    require(SCHEDULE[b][p] == "ABCD"[LAYOUTS.index(layout)], "arm order changed")
    require((r["index_bytes"], r["retained_bytes"]) == storage[layout][:2], "layout mismatch")
    counts = [r[x] for x in ("first_calls", "warm_calls", "sweep_calls", "checked_answers")]
    require(counts == [N, 3 * N, 4 * N, 8 * N], "incomplete block")
    require(
        all(
            r[k]
            for k in (
                "query_wall_ns",
                "memory_wall_ns",
                "query_peak_rss",
                "memory_peak_rss",
                "rss_base",
                "rss_raw",
                "rss_both",
                "rss_live",
                "validate_ns",
            )
        ),
        "missing process measurement",
    )
    require(all(r[f"sweep{i}_ns"] for i in range(4)), "zero sweep")
    r["open"] = r["read_ns"] + r["validate_ns"] + r["drop_ns"]
    r["batch"] = sum(r[f"sweep{i}_ns"] for i in range(4))


def processes(directory, storage):
    fields = PROCESS.split()
    blocks = {}
    for arm, *numbers in table(directory / "processes.csv", fields):
        row = dict(zip(fields[1:], map(integer, numbers), strict=True))
        validate_process(row, arm, storage)
        key = arm, row["block"]
        require(key not in blocks, "duplicate process block")
        blocks[key] = row
    require(len(blocks) == 32, "missing process block")
    return blocks


def samples(directory, arm, blocks):
    header = ["id"] + [f"b{b}_{p}" for b in BLOCKS for p in ("first", "warm1", "warm2", "warm3")]
    records = []
    for j, (key, *row) in enumerate(table(directory / (arm + ".csv"), header)):
        require(integer(key) == j, "missing or repeated clock ID")
        records.append(tuple(map(integer, row)))
    require(len(records) == N, "incomplete clock count")
    for b in BLOCKS:
        process = blocks[arm, b]
        timed = sum(sum(r[4 * b : 4 * b + 4]) for r in records)
        require(
            timed + process["open"] + process["batch"] <= process["query_wall_ns"],
            "intervals exceed process wall",
        )
    return records
