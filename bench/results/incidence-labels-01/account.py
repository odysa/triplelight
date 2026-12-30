"""Reconcile the original paired ledger with charges separated by file and region."""

import csv
import json
from collections import Counter

ARMS = ("point", "window", "grid", "large")
UNITS = ("bytes", "4096", "16384", "calls")
METER = ("bytes", "4096", "16384", "pread_calls")
PAIR = (
    "frame request mode op arm bytes 4096 16384 calls hint_bytes hint_pages_4096"
).split()
LANES = "axes histogram walk samples main tail".split()
HINTS = "hint_header hint_offsets hint_slots hint_cold".split()
DETAIL = ["row", *LANES, *HINTS, "hint_calls", "hint_pages_16384"]


def need(ok, message):
    if not ok:
        raise ValueError(message)


def tsv(rows):
    return "".join("\t".join(map(str, r)) + "\n" for r in rows).encode()


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False)


def check_builder(plan, registration, bill):
    """Derive the side file extents and fixed builder charges over the full population."""
    space = dict(
        frames=0, selected=0, slots=0, cold=0, header=64, offsets=8 * (len(plan) + 1)
    )
    charges = Counter()
    peak = 0
    for i, r in enumerate(plan):
        n, g, mode = r["n"], r["g"], r["mode"]
        need(i == r["i"], "plan order")
        if mode == "I" or n <= 512:
            continue
        size = 2 * g + n // 64
        cuts = (n - 1) // 1024 if mode == "H" and r["b"] > 10 else 0
        space["slots"] += (size * (n - 1).bit_length() + 7) // 8
        space["cold"] += 4 * cuts
        space["selected"] += n
        space["frames"] += 1
        peak = max(peak, 4 * (5 * g + 1 + size + cuts))
        charges["main"] += (n * (2 if mode == "H" else (g - 1).bit_length()) + 7) // 8
        if mode == "H":
            charges["tail"] += ((n - r["hot"]) * (g - 4).bit_length() + 7) // 8
        charges["headers"] += 264
        charges["directory"] += 32
        lo, hi = 0, len(plan)
        while lo < hi:
            mid = (lo + hi) // 2
            charges["directory"] += 32
            if i == mid:
                break
            if i < mid:
                hi = mid
            else:
                lo = mid + 1
    space["total"] = sum(space[k] for k in ("header", "offsets", "slots", "cold"))
    need(
        space == registration["advice_plan"] == bill["space"]
        and space["total"] <= 24 << 20,
        "sample extent",
    )
    # Axis reads depend on the actual packed pages. The call count is also an observation.
    charges["axes"] = bill["by_region"]["axes"]
    need(
        charges == bill["by_region"]
        and 0 < charges["axes"]
        and sum(charges.values()) == bill["read"] <= 2 << 30
        and 0 < bill["calls"] <= 1000000
        and bill["max_array_payload"] == peak,
        "builder account",
    )


def rows(raw, header):
    reader = csv.reader(raw.decode("ascii").splitlines(), delimiter="\t")
    need(next(reader, None) == header, "schema")
    for cells in reader:
        need(len(cells) == len(header), "width")
        yield cells


def integers(xs):
    need(
        all(x.isdecimal() and len(x) < 10 and str(int(x)) == x for x in xs),
        "noncanonical charge",
    )
    return list(map(int, xs))


def check_meter(cost):
    n, p4, p16, calls = cost
    need(
        0 < calls <= min(65536, n)
        and n <= 32 << 20
        and 0 < p16 <= p4 <= min(n, 4 * p16),
        "meter budget",
    )


def expensive(row):
    span = min(row["n"], 1 << row["b"])
    if row["mode"] == "F":
        bits = span * (row["g"] - 1).bit_length()
    else:
        bits = 2 * span + min(span, row["n"] - row["hot"]) * (row["g"] - 4).bit_length()
    return bits > 8192 * 8


def charge(row, request, arm, counters, detail):
    mode = row["mode"]
    i, j, op, old = request
    base = old["coarse"]
    ref = tuple(base[k] for k in METER)
    parts = dict(zip(DETAIL[1:], detail, strict=True))
    total = tuple(counters[:4])
    check_meter(total)
    hint = (counters[4], counters[5], parts["hint_pages_16384"], parts["hint_calls"])
    core = tuple(x - y for x, y in zip(total, hint, strict=True))
    check_meter(core)
    main = {k: base[k] for k in ("directory", "headers")}
    main.update({k: parts[k] for k in LANES})
    need(sum(main.values()) == core[0], "core components")
    paid = {k: parts[k] for k in HINTS}
    need(sum(paid.values()) == hint[0], "side components")
    if mode == "I":
        need(total == ref and all(main[k] == base[k] for k in main), "inverse control")
    if mode != "H":
        need(not parts["tail"] and not parts["hint_cold"], "cold bytes")
    if mode == "F":
        need(not parts["samples"], "F block samples")
    if hint[0]:
        check_meter(hint)
        need(
            arm in ("grid", "large")
            and mode in "FH"
            and row["n"] > 512
            and (arm == "grid" or expensive(row)),
            "unavailable advice",
        )
        count = parts["hint_header"] // 64
        need(
            count in ((1, 2) if op == "cross_hit" else (1,))
            and parts["hint_header"] == 64 * count
            and parts["hint_offsets"] == 16 * count
            and parts["hint_cold"] % 4 == 0
            and hint[3] >= count * 2,
            "grid metadata",
        )
    else:
        need(not any(hint), "free advice")
    return total, hint, main | paid


def panel(frames, points, paired, detail):
    """Reassemble requests in order and require every arm for every frame."""
    a = rows(paired, PAIR)
    b = rows(detail, DETAIL)
    records = []
    by_region = Counter()
    serial = 0
    for row, _, requests in frames:
        _, pso, pos = points(row)
        mode = row["mode"]
        for req in requests:
            i, j, op, old = req
            costs = {
                name: tuple(old[name][k] for k in METER) for name in ("seg", "coarse")
            }
            billed = {}
            for name in ARMS:
                left = next(a, None)
                right = next(b, None)
                need(
                    left
                    and left[:5] == [str(i), str(j), mode, op, name]
                    and right
                    and right[0] == str(serial),
                    "request order or missing charge",
                )
                serial += 1
                data = charge(row, req, name, integers(left[5:]), integers(right[1:]))
                costs[name] = data[0]
                billed[name] = data
                for k, v in data[2].items():
                    if v:
                        by_region[name, mode, k] += v
            if not op.startswith(("member_", "count_", "star_", "cross_")):
                need(billed["window"] == billed["point"], "window leak")
            if op != "cross_hit":
                used = "grid" if expensive(row) else "window"
                need(billed["large"] == billed[used], "large guard")
            tag = None
            if op == "pos":
                tag = (
                    "pos_edge"
                    if pos[j - len(pso)] in (0, row["n"] - 1)
                    else "pos_interior"
                )
            records.append((i, j, op, mode, tag, costs))
    need(next(a, None) is None and next(b, None) is None, "extra requests")
    regions = tsv(
        [["arm", "mode", "region", "bytes"]]
        + [[*k, v] for k, v in sorted(by_region.items())]
    )
    return records, regions
