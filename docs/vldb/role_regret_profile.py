"""Forecast ordered probes with the frozen Safe byte table and clipped comparator."""

from collections import Counter
from functools import lru_cache
import json
import struct

from . import role_regret_calls as calls, role_regret as model, role_safe_table as table
from .role_costs import require
from .role_prices import digest


PACKET = calls.PACKET.with_name("regret-profile.json")
ARMS = ("dynamic", "finger", "clipped", "safe", "point")
PAIRS = (("safe", "clipped"), ("clipped", "finger"), ("safe", "finger"))


@lru_cache(maxsize=None)
def paths(n, m):
    d, f = model.depths(n), model.depths(m)
    return d, f, tuple(model.clipped(n, m))


def gap(costs, y):
    """Odd y denotes equality. Even y lies in the gap between adjacent keys."""
    i = y//2
    if y % 2:
        return costs[i]
    return max(costs[i-1] if i else 0, costs[i] if i < len(costs) else 0)


def scheduled(payload, n, m, y):
    index, = struct.unpack_from("<H", payload, table.address(n, m))
    start, price = 0, 0
    while index:
        pivot, a, b = table.NODE.unpack_from(payload, table.HEAD + table.NODE.size*index)
        i = start+pivot
        price += 1
        if y < 2*i+1:
            index = a
        elif y > 2*i+1:
            index, start = b, i+1
        else:
            break
    return price


def quote(payload, n, m, y, d, f):
    if n == 0:
        require(0 <= m <= 2 and y == 0 and (m > 0) == (f > 0) and f <= min(d, m),
                "small suffix")
        return f, f
    require(3 <= m <= n <= 128 and 0 <= y <= 2*m, "invalid span")
    dynamic, finger, clipped = paths(n, m)
    if y or m == n:
        require(d == gap(dynamic, y+2*(n-m)), "dynamic bucket")
    else:
        # The exact rank in the old left gap need not survive the cut.
        require(3 <= d <= max(model.depths(n)), "invalid old prefix")
    require(f == gap(finger, y), "finger bucket")
    c, s = gap(clipped, y), scheduled(payload, n, m, y)
    require(c <= d and s <= min(d, f+2), "probe contract")
    return c, s


def quote_row(payload, line, row):
    values = list(map(int, line.split()))
    require(len(values) % 6 == 0, "partial record")
    work = Counter(n=1, wide=row["wide"])
    maxima = {}
    previous = ()
    for i in range(0, len(values), 6):
        n, m, y, d, f, count = values[i:i+6]
        shape = n, m, y, d, f
        require(count > 0 and shape > previous and 0 <= d <= 9, "invalid multiplicity or order")
        previous = shape
        c, s = quote(payload, *shape)
        prices = dict(zip(ARMS, (d, f, c, s, min(d, f)), strict=True))
        work["calls"] += count
        if n:
            work["roots"] += count
            work["nodes"] += s*count
            if 1 < y < 2*m-1:
                work["clipped_probes"] += (c-2)*count
                work["safe_inside"] += s*count
        for name, value in prices.items():
            work[name] += value*count
        for a, b in PAIRS:
            delta = prices[a]-prices[b]
            kind = "gain" if delta < 0 else "loss" if delta > 0 else "tie"
            work[f"{a}_{b}_{kind}"] += count
            for key, z in ((a+"_"+b, delta), (b+"_"+a, -delta)):
                if key not in maxima or maxima[key][0] < z:
                    maxima[key] = [z, list(shape)]
    require(work["calls"] == row["leaders"], "leaders")
    for name in ("dynamic", "finger"):
        require(work[name] == row[name+"_comparisons"]+row[name+"_probes"], "comparison sum")
    require(work["clipped"] == row["finger_comparisons"] + work["clipped_probes"],
            "changed boundaries")
    work["fallback_comparisons"] = work["safe"]-work["nodes"]
    work["table_bytes"] = work["roots"]*2 + work["nodes"]*table.NODE.size
    for a, b in PAIRS:
        change = work[a]-work[b]
        mark = "fewer" if change < 0 else "more" if change > 0 else "tied"
        work[f"{a}_{b}_{mark}"] = 1
    return work, maxima


def quotes():
    data = json.loads(calls.unpack())
    require(data["inputs"] == calls.inputs(), "different observer")
    history = json.loads(calls.threshold.PACKET.read_bytes())
    payload = table.generate()
    for family in ("panels", "extras"):
        require(data[family].keys() == history[family].keys(), "different cases")
        for name, lines in data[family].items():
            reference = history[family][name]
            jobs = calls.threshold.decode(reference)
            for ref, sample in zip(reference, lines, strict=True):
                mode, policy, star, *_ = ref.split()
                for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                    key = view, policy, int(star)
                    work, maxima = quote_row(payload, sample, jobs.pop(key))
                    yield family, name, key, work, maxima
            require(not jobs, "missing prices")


def summary():
    groups, examples = {}, {}
    for family, name, key, work, maxima in quotes():
        for label in (family, family+"/"+key[1]):
            groups.setdefault(label, Counter()).update(work)
        for tag, (value, shape) in maxima.items():
            cur = examples.setdefault(family, {})
            if tag not in cur or value > cur[tag][0]:
                cur[tag] = [value, name, *key, shape]
    require(groups["panels"]["n"] == 1248 and groups["extras"]["n"] == 960, "incomplete panel")
    return dict(calls=digest(calls.unpack()), safe=table.SHA256,
                groups=groups, worst=examples)


if __name__ == "__main__":
    print(json.dumps(summary(), sort_keys=True, indent=2))
