"""Segment merged diagnostic streams on completion of each request."""
import re
from decimal import Decimal

from protocol import ARM, BYPASS, Q1, Q3, Q4, require

# The immutable 4-order bases use different physical term IDs.
LAYOUT = {
    "bsbm": (1152921504609339417, 1152921504609339406, 1_600_000, 3_552_772),
    "bi11": (1152921504634249417, 1152921504634249406, 17_600_000, 38_752_772),
}
PAIR = re.compile(r"pair_cache status=(\w+) key=(\d+) value=(\d+) bytes=(\d+) resident=(\d+) rows=(\d+) reason=(\w+)")
COLUMN = re.compile(r"column_cache status=(\w+) predicate=(\d+) bytes=(\d+) resident=(\d+) rows=(\d+) reason=(\w+)")
JOIN = re.compile(r"plan_trace strategy=shared-count-join-(\w+)-ranked patterns=2 in=1 out=(\d+) us=(\d+)"
                  r"(?: pair_guard=iri pair_mode=(projection|adaptive) iri_prefix=(false)| pair_gate=(columns))?")
TICK = {"ids": re.compile(r"(\d+) ([01]) (\d+) (\d+) (\d+)"),
        "http": re.compile(r"HTTP (\d+) ([01]) (\d+) (\d+) (\d+) (\d+)")}
OPEN = {"ids": re.compile(r"open and statistics in ([0-9]+(?:\.[0-9]+)?)(s|ms|µs|ns)"),
        "http": re.compile(r"statistics ready after ([0-9]+\.[0-9]+)(s)")}


def split(job, raw):
    chunks = []
    pending = []
    opening = None
    api = job["api"]
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if found := OPEN[api].fullmatch(line):
            require(not chunks and opening is None, "late or repeated startup")
            opening = int(Decimal(found[1]) * {"s":10**9, "ms":10**6, "µs":1000, "ns":1}[found[2]])
        elif found := TICK[api].fullmatch(line):
            require(opening is not None, "measurement before statistics")
            chunks.append((list(map(int, found.groups())), pending))
            pending = []
        elif line.startswith(("plan_trace ", "column_cache ", "pair_cache ")):
            pending.append(line)
        elif line.startswith(("HTTP ", "statistics failed")) or line[:1].isdigit() or any(
            x in line for x in ("column_cache", "pair_cache", "pair_guard=", "pair_mode=", "pair_gate=", "iri_prefix=", "plan_trace")):
            raise ValueError(f"unexpected record {line[:180]}")
    return opening, chunks, pending


def expected_columns(suite, stage):
    k, v, n, _ = LAYOUT[suite]
    if stage == "seen":
        return [(p, "seen", 0, 0, 0, "first") for p in (k, v)]
    second = stage == "ready"
    why = "direct" if second else "resident"
    if suite == "bi11":
        key = (k, "rejected", 0, 0 if second else 70_402_696, n,
               "encoding" if second else "cached")
        value = (v, stage, 70_402_696, 70_402_696, n, why)
    else:
        key = (k, stage, 7_040_008, 7_040_008 if second else 13_442_704, n, why)
        value = (v, stage, 6_402_696, 13_442_704, n, why)
    return [key, value]


def control(suite, key, turn, plans, columns):
    # Check admission of the other predicates without freezing cost estimates.
    large = suite == "bi11"
    k, v, n, _ = LAYOUT[suite]
    state = expected_columns(suite, "hit")
    resident = state[1][3]
    if key == Q1:
        predicate = v + 1
        expected = [("factorized-tree", 7, 80)]
        other = (("budget", 0, resident, n, "probation") if large else
                 ("ready", 6_480_008, 19_922_712, n, "direct"))
    else:
        predicate = k - (2 if large else 5)
        expected = [("greedy", 2, 32_450 if large else 2950),
                    ("planner" if large else "greedy", 3, 110_000 if large else 10_000)]
        other = (("cap", 0, resident, 2_596_000, "work") if large else
                 ("ready", 3_207_608, 23_130_320, 800_000, "direct"))
    marker = other if turn else ("seen", 0, resident, 0, "first")
    want = (state[:1] if key == Q1 else []) + [(predicate, *marker)]
    require(columns == want, "control column schedule")
    require(len(plans) == len(expected), "control plan count")
    for line, (strategy, patterns, out) in zip(plans, expected):
        require(not any(x in line for x in ("pair_", "iri_prefix", "shared-count-join")),
                "pair attribution on negative control")
        prefix = f"plan_trace strategy={strategy} patterns={patterns} in=1 out={out} us="
        require(line.startswith(prefix) and re.fullmatch(r"[0-9]+(?: .*)?", line[len(prefix):]),
                "control strategy")


def route(job, index, turn, key, lines):
    if job["phase"] == "timed":
        require(not lines, "instrumented timing")
        return None
    plans, columns, pair = [], [], []
    for line in lines:
        if line.startswith("plan_trace "):
            plans.append(line)
        elif m := COLUMN.fullmatch(line):
            columns.append((int(m[2]), m[1], int(m[3]), int(m[4]), int(m[5]), m[6]))
        elif m := PAIR.fullmatch(line):
            pair.append(dict(status=m[1], key=int(m[2]), value=int(m[3]), bytes=int(m[4]),
                             resident=int(m[5]), rows=int(m[6]), reason=m[7]))
        else:
            raise ValueError("malformed or unexpected event")
    suite = job["suite"]
    records = [dict(predicate=k, status=s, bytes=b, resident=r, rows=n, reason=w)
               for k, s, b, r, n, w in columns]
    if key in (Q1, Q4):
        require(not pair, "pair touched on Q1/Q4")
        control(suite, key, turn, plans, columns)
        return dict(strategies=[s.split()[1] for s in plans], columns=records)
    require(len(plans) == 1 and (m := JOIN.fullmatch(plans[0])), "unexpected shared count strategy")
    k, v, n, charge = LAYOUT[suite]
    first = index == turn == 0
    stage = "seen" if first else "ready" if index == 1 and not turn else "hit"
    require(columns == expected_columns(suite, stage), "ordinary column admission or accounting")
    mode = ARM[job["arm"]] if key not in BYPASS else None
    columns_win = mode == "adaptive" and suite == "bsbm" and not first
    attempt = mode is not None and not columns_win
    direct = attempt and not first
    require(len(pair) == int(attempt), "unexpected pair touch count")
    sequence = ["column_cache", "column_cache"] + ["pair_cache"] * int(attempt) + ["plan_trace"]
    require([line.split()[0] for line in lines] == sequence, "changed event order")
    if attempt:
        expected = dict(key=k, value=v, status=stage, bytes=charge if direct else 0,
                        rows=n if direct else 0, resident=columns[1][3] + (charge if direct else 0),
                        reason=dict(seen="first",ready="pair",hit="resident")[stage])
        require(pair[0] == expected, "pair activation or residency mismatch")
    ordinary = "dense" if first or suite == "bi11" else "columns"
    require(m[1] == ("pair" if direct else ordinary), "unexpected strategy")
    require(int(m[2]) == (13 if key == "key_asc" else 10), "physical cut")
    require(m[4] == (mode if direct else None), "guard or mode")
    require(m[5] == ("false" if direct else None), "prefix attribution")
    require(m[6] == ("columns" if columns_win else None), "adaptive gate attribution")
    return dict(strategy=m[1], rows=int(m[2]), microseconds=int(m[3]), guard=m[4], prefix=m[5],
                gate=m[6], pair=pair, columns=records)
