"""Check cold-start pairs and keep residency failures, restarts and unsuccessful requests."""
from collections import Counter
from math import ceil


def classify(first, second):
    if (first["repeat"], second["repeat"]) != (-1, 0) or first["worker"] != second["worker"]:
        raise ValueError("incorrect pair order")
    history = first["resident_bytes"]
    if not (isinstance(history, list) and 1 <= len(history) <= 3
            and all(type(v) is int and v >= 0 for v in history)
            and all(history[:-1]) and (history[-1] == 0 or len(history) == 3)):
        raise ValueError("invalid eviction history")
    if (type(first["startup_ns"]) is not int or first["startup_ns"] <= 0
            or {"resident_bytes", "startup_ns"} & second.keys()):
        raise ValueError("invalid startup measurement")
    starts = (first["start"], second["start"])
    if not all(type(v) is int for v in starts) or not (1 <= starts[0] <= 2 and 0 <= starts[1] - starts[0] <= 1):
        raise ValueError("invalid start counter")
    if history[-1] != 0:
        return "still_resident"
    if starts != (1, 1):
        return "restarted"
    if first["status"] != "ok" or second["status"] != "ok":
        return "incomplete"
    return "paired"


def distribution(values):
    ordered = sorted(values)
    n = len(values)
    return {f"p{p}_ms": ordered[ceil(n*p/100)-1] / 1e6 for p in (50, 95, 99)} | {
        "n": n, "sum_ms": sum(ordered) / 1e6, "serial_qps": n * 1e9 / sum(ordered)
    }


def summarize(manifest, data):
    if (manifest["cache_pair"] != "evict-before-start-v1" or manifest["diagnostics"]
            or manifest["runs"] != 1 or manifest["warmups"] != 1 or len(manifest["query_sha256"]) != 1):
        raise ValueError("cache protocol changed")
    arms = {}
    common = None
    matched = {}
    for arm, rows in data.items():
        track, valid = Counter(), {}
        if len(rows) % 2:
            raise ValueError("missing repeat")
        for i, (first, second) in enumerate(zip(rows[::2], rows[1::2])):
            status = classify(first, second)
            track[status] += 1
            if status == "paired":
                valid[i] = (first, second)
        common = set(valid) if common is None else common.intersection(valid)
        matched[arm] = valid
        arms[arm] = dict(starts=len(rows)//2, pairs=dict(track),
                         first=dict(Counter(r["status"] for r in rows[::2])),
                         repeat=dict(Counter(r["status"] for r in rows[1::2])),
                         hwm_bytes=max(row.get("hwm_bytes", 0) for row in rows))
    # Position i is the same block and half of the palindrome for every arm.
    if common:
        for arm, pairs in matched.items():
            first, warm = zip(*(pairs[i] for i in sorted(common)))
            setup = [r["startup_ns"] for r in first]
            arms[arm].update(
                startup_ms=sum(setup) / 1e6,
                startup_and_first=distribution([r["wall_ns"] + r["startup_ns"] for r in first]),
                first_request=distribution([r["wall_ns"] for r in first]),
                warm_request=distribution([r["wall_ns"] for r in warm]),
            )
    return dict(mode=manifest["mode"], query=next(iter(manifest["query_sha256"])),
                common_positions=sorted(common or ()), arms=arms)
