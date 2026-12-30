"""Arithmetic on matched quartets. Ratios use integer sums before output rounding."""
from fractions import Fraction
from statistics import median

from receipt import APIS, ARMS, LABEL, check, table

CONTRASTS = (("VW", "VS"), ("SW", "SS"), ("SS", "VS"), ("SW", "VW"))
CLOCKS = ("first_api_ns", "repeat_api_ns", "total_api_ns", "total_wall_ns", "startup_ns", "worker_ns")


def number(q):
    return f"{float(q):.9f}"


def calls(r, field="api"):
    return [r[f"{field}{i}_ns"] for i in range(1, 5)]


def durations(rows):
    first = sum(r["api1_ns"] for r in rows)
    total = sum(sum(calls(r)) for r in rows)
    wall = sum(sum(calls(r, "wall")) for r in rows)
    values = first, total - first, total, wall, sum(r["startup_ns"] for r in rows), sum(r["worker_ns"] for r in rows)
    return dict(zip(CLOCKS, values, strict=True))


def prefix(rows, clock):
    values = [sum(sum(calls(r, clock)[:n]) for r in rows) for n in range(1, 5)]
    start = sum(r["startup_ns"] for r in rows) if clock == "step" else 0
    return [v + start for v in values]


def lead(values):
    return next((i + 1 for i in range(4) if all(q < 1 for q in values[i:])), "-")


def latency(samples):
    ordered = sorted(samples)
    n = len(ordered)
    return [ordered[(n * pct + 99) // 100 - 1] for pct in (50, 95, 99)]


def effects(group, metric):
    times = {a: durations(rows)[metric] for a, rows in group.items()}
    vs, vw, ss, sw = [times[a] for a in ARMS]
    return times, Fraction(sw * vs, ss * vw), (sw - ss) - (vw - vs)


def contrast(group, metric, a, b):
    pairs = []
    for case in range(13):
        x, y = (durations([r for r in group[arm] if r["case"] == case])[metric] for arm in (a, b))
        pairs.append(Fraction(x, y))
    win, tie, loss = sum(p < 1 for p in pairs), pairs.count(1), sum(p > 1 for p in pairs)
    return [number(median(pairs)), win, tie, loss, pairs.index(max(pairs)), number(max(pairs))]


def strata(roster):
    for column, values in (("group", ("head", "interior", "tail", "beyond")), ("id", ("155", "158"))):
        for value in values:
            yield value, lambda r, k=column, v=value: roster[r["case"]][k] == v
    for src in ("155", "158"):
        for group in ("head", "interior", "tail", "beyond"):
            cases = {c["case"] for c in roster if c["id"] == src and c["group"] == group}
            yield f"{src}_{group}", lambda r, ids=cases: r["case"] in ids
    yield "except_155_interior", lambda r: r["case"] not in (1, 10)
    for i in range(4):
        yield f"block{i+1}", lambda r, b=i + 1: r["block"] == b
        yield f"position{i+1}", lambda r, p=i: r["slot"] % 4 == p
    for i in range(13):
        yield f"page{i}", lambda r, c=i: r["case"] == c


def tables(timed, roster):
    totals, contrasts, prefixes, tails, split = [], [], [], [], []
    for api in APIS:
        group = {a: [r for r in timed if (r["api"], r["arm"]) == (api, a)] for a in ARMS}
        for arm, rows in group.items():
            metrics = durations(rows)
            read = sum(r["ready_io_read_bytes"] for r in rows)
            later = sum(r["last_io_read_bytes"] for r in rows) - read
            totals.append([api, arm, len(rows), *metrics.values(), sum(r["prep_ns"] for r in rows),
                           sum(r["elapsed_ns"] for r in rows), max(r["rss_bytes"] for r in rows),
                           max(r["scratch_peak"] for r in rows), read, later])
            for label, positions in (("first", (0,)), ("repeat", (1, 2, 3)), ("all", range(4))):
                samples = [calls(r)[i] for r in rows for i in positions]
                rate = Fraction(len(samples) * 10 ** 9, sum(samples))
                tails.append([api, arm, label, len(samples), sum(samples), *latency(samples), number(rate)])
        for metric in CLOCKS:
            times, interaction, diff = effects(group, metric)
            for a, b in CONTRASTS:
                ratio = Fraction(times[a], times[b])
                contrasts.append([api, metric, a + "/" + b, number(ratio), *contrast(group, metric, a, b),
                                  number(interaction), diff])
        for clock in ("api", "step"):
            sums = {a: prefix(rows, clock) for a, rows in group.items()}
            for a, b in (*CONTRASTS, ("SW", "VS")):
                ratios = [Fraction(x, y) for x, y in zip(sums[a], sums[b], strict=True)]
                prefixes.append([api, "launch" if clock == "step" else "api", a + "/" + b,
                                 *sums[a], *sums[b], *map(number, ratios), lead(ratios)])
        for name, matches in strata(roster):
            part = {a: [r for r in rows if matches(r)] for a, rows in group.items()}
            n = len(part["VS"])
            check(n > 0 and all(len(rows) == n for rows in part.values()), "unpaired stratum")
            for metric in CLOCKS:
                times, _, _ = effects(part, metric)
                split.append([api, name, n, metric, *[times[a] for a in ARMS],
                              *[number(Fraction(times[a], times[b])) for a, b in CONTRASTS]])
    return {
        "totals.tsv": table(["api", "arm", "workers", *CLOCKS, "prep_ns", "elapsed_ns", "max_rss_B",
                             "max_scratch_B", "ready_read_B", "after_ready_read_B"], totals),
        "effects.tsv": table(("api clock ratio sum_ratio median_page_ratio wins ties losses worst_page "
                              "worst_ratio interaction_ratio interaction_ns").split(), contrasts),
        "prefix.tsv": table(("api clock ratio a1_ns a2_ns a3_ns a4_ns b1_ns b2_ns b3_ns b4_ns "
                             "r1 r2 r3 r4 first_lead_through_four").split(), prefixes),
        "latency.tsv": table("api arm cohort n sum_ns p50_ns p95_ns p99_ns serial_per_api_s".split(), tails),
        "strata.tsv": table(["api", "stratum", "workers_per_arm", "clock", *ARMS,
                             *[a + "/" + b for a, b in CONTRASTS]], split),
    }


def crosscheck(timed, saved):
    """Compare independent integers to all 156 page-arm-interface cells of the private analysis."""
    for api in APIS:
        full = saved["interfaces"][api]["complete_cases"]
        check(full["counts"] == 13, "complete panel")
        for label, arm in LABEL.items():
            rows = [r for r in timed if (r["api"], r["arm"]) == (api, arm)]
            for i in range(13):
                cell = full["panel"][str(i)][label]
                sel = [r for r in rows if r["case"] == i]
                check(all(cell[m] == ns for m, ns in durations(sel).items()) and
                      cell["api_prefix"] == prefix(sel, "api") and cell["launch_prefix"] == prefix(sel, "step")
                      and cell["max_rss_bytes"] == max(r["rss_bytes"] for r in sel), "panel clock")
            for tag, ix in (("first", [0]), ("repeat", [1, 2, 3]), ("pooled", range(4))):
                samples = [calls(r)[i] for r in rows for i in ix]
                dist = full["latency"][label][tag]
                check(dist["sum_ns"] == sum(samples) and len(samples) == dist["n"] and
                      [dist[f"p{p}_ns"] for p in (50, 95, 99)] == latency(samples), "call distribution")
