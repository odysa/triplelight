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
                  r"(?: pair_guard=iri pair_mode=(projection|prefix) iri_prefix=(true|false))?")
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
            x in line for x in ("pair_cache", "pair_guard=", "pair_mode=", "iri_prefix=", "plan_trace")):
            raise ValueError(f"unexpected record {line[:180]}")
    return opening, chunks, pending


def route(job, index, turn, key, lines):
    if job["phase"] == "timed":
        require(not lines, "instrumented timing")
        return None
    plans = [x for x in lines if x.startswith("plan_trace ")]
    columns = []
    pair = []
    for line in lines:
        if line.startswith("column_cache "):
            m = COLUMN.fullmatch(line)
            require(m, "column format")
            columns.append(dict(status=m[1], predicate=int(m[2]), bytes=int(m[3]),
                                resident=int(m[4]), rows=int(m[5]), reason=m[6]))
        elif line.startswith("pair_cache "):
            m = PAIR.fullmatch(line)
            require(m, "pair format")
            pair.append(dict(status=m[1], key=int(m[2]), value=int(m[3]), bytes=int(m[4]),
                             resident=int(m[5]), rows=int(m[6]), reason=m[7]))
    require(plans, "missing trace")
    if key in (Q1, Q4):
        require(not pair and all(s.startswith("plan_trace strategy=") and
                                 "shared-count-join" not in s and "pair_guard=" not in s
                                 and "pair_mode=" not in s and "iri_prefix=" not in s for s in plans),
                "pair touched on Q1/Q4")
        return dict(strategies=[s.split()[1] for s in plans], columns=columns)
    require(len(plans) == 1 and (m := JOIN.fullmatch(plans[0])), "unexpected shared count strategy")
    suite = job["suite"]
    pk, pv, n, charge = LAYOUT[suite]
    require([c["predicate"] for c in columns] == [pk, pv], "ordinary column touch schedule")
    first = index == turn == 0
    stage = "seen" if first else "ready" if index == 1 and not turn else "hit"
    desired = [stage, stage]
    if suite == "bi11" and not first:
        desired[0] = "rejected"
    require([c["status"] for c in columns] == desired, "ordinary admission")
    mode = ARM[job["arm"]] if key not in BYPASS else None
    require(len(pair) == int(bool(mode)), "pair event count")
    if mode:
        x = pair[0]
        require((x["key"], x["value"], x["status"]) == (pk, pv, stage), "pair identity")
        require(x["bytes"] == (0 if first else charge) and x["rows"] == (0 if first else n),
                "pair charge or cardinality")
        require(x["bytes"] <= x["resident"] <= (6144 << 20) // 56, "pair resident bound")
        if not first:
            x["predicted_ready_resident"] = 109_155_468 if suite == "bi11" else 16_995_476
            x["delta_to_ready_prediction"] = x["resident"] - x["predicted_ready_resident"]
        require(x["reason"] == dict(seen="first",ready="pair",hit="resident")[stage], "pair reason")
    ordinary = "dense" if first or suite == "bi11" else "columns"
    direct = bool(mode) and not first
    require(m[1] == ("pair" if direct else ordinary), "unexpected strategy")
    require(int(m[2]) == (13 if key == "key_asc" else 10), "physical cut")
    require(m[4] == (mode if direct else None), "guard or mode")
    is_prefix = mode == "prefix" and ((key == Q3 and suite == "bi11") or
                                      key in ("missing", "key_asc", "key_desc"))
    require(m[5] == (str(is_prefix).lower() if direct else None), "prefix attribution")
    return dict(strategy=m[1], rows=int(m[2]), microseconds=int(m[3]), guard=m[4], prefix=m[5],
                pair=pair, columns=columns)
