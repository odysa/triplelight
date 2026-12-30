"""Extract and check only operation names, resource counters and frame ordinals."""

import csv
from collections import Counter

REGIONS = "directory headers axes histogram walk samples main tail".split()
UNITS = ("bytes", "4096", "16384", "pread_calls")
FIELDS = "i request op role".split() + list(UNITS) + REGIONS
ROLES = ("oracle", "seg", "coarse")
NEGATIVES = ("member_absent", "member_hole", "count_miss", "star_past")
CROSS = {66: 1690, 1690: 66}
IMAGES = {"seg": 8004449712, "coarse": 4814939928}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def tsv(rows):
    return "".join("\t".join(map(str, r)) + "\n" for r in rows).encode()


def strip(private):
    """Project an authenticated, fully matched holder ledger. Never emit arguments or answers."""
    out = [FIELDS]

    def one(i, j, name, role, cost):
        parts = cost["by_region"]
        need(set(parts) <= set(REGIONS), "unexpected region")
        image = IMAGES["coarse" if role == "coarse" else "seg"]
        values = []
        for unit in UNITS:
            if unit in ("bytes", "pread_calls"):
                values.append(cost[unit])
            else:
                count = cost[unit]["distinct"]
                padded = count * int(unit)
                # The footer read always touches the file's final page.
                need(
                    cost[unit]["padded_bytes"] == padded
                    and cost[unit]["file_bytes"] == padded - (-image % int(unit)),
                    "EOF accounting",
                )
                values.append(count)
        out.append([i, j, name, role, *values, *[parts.get(k, 0) for k in REGIONS]])

    for frame in private:
        i = frame["i"]
        one(i, -1, "prepare", "source", frame["prepared"])
        for j, request in enumerate(frame["records"]):
            for role in ROLES:
                need("value" in request[role], "failed trial")
                one(i, j, request["op"], role, request[role]["cost"])
    return tsv(out)


def directory(i):
    lo, hi = 0, 8604
    size = 32
    while lo < hi:
        size += 32
        mid = (lo + hi) // 2
        if mid == i:
            return size
        if mid < i:
            lo = mid + 1
        else:
            hi = mid
    raise ValueError("predicate index")


def verify_cost(row, j, op, role, cost, slots):
    i = row["i"]
    extra = op == "cross_hit" or (op == "prepare" and i in CROSS)
    coarse = role == "coarse"
    expected = directory(i) + (directory(CROSS[i]) if extra else 0)
    need(
        cost["directory"] == expected
        and cost["headers"] == (264 if coarse else 248) * (1 + int(extra)),
        "footer, binary search or header",
    )
    need(
        all(v >= 0 for v in cost.values())
        and sum(cost[k] for k in REGIONS) == cost["bytes"] <= 32 << 20,
        "region totals",
    )
    need(0 < cost["pread_calls"] <= min(65536, cost["bytes"]), "pread budget")
    small, large = cost["4096"], cost["16384"]
    need(0 < large <= small <= min(cost["bytes"], 4 * large), "page union")
    if not coarse:
        need(not any(cost[k] for k in REGIONS[3:]), "SEG navigation")
        return
    mode = row["mode"]
    if mode != "H":
        need(not cost["tail"], "cold tail")
    if mode == "F":
        need(not cost["samples"], "direct labels")
    if not extra and row["n"] <= 1 << row["b"]:
        need(not cost["histogram"], "single block")
    if not extra and row["g"] <= row["R"]:
        need(not cost["walk"], "single group")
    if op == "pso":
        i = slots[j]
        b = row["b"]
        width = (row["g"] - 1).bit_length()
        if mode == "I":
            span = min(1 << b, row["n"] - ((i >> b) << b))
            need(cost["main"] == (span * b + 7) // 8, "local inverse extent")
        elif mode == "F":
            need(cost["main"] == ((i * width) % 8 + width + 7) // 8, "direct field")
        else:
            need(
                cost["main"] in (1, 1 + ((i % (1 << b)) + 3) // 4),
                "hot label or cold prefix",
            )


def parse(data, panel, points):
    reader = csv.reader(data.decode("ascii").splitlines(), delimiter="\t")
    need(next(reader, None) == FIELDS, "cost header")

    def read(row, j, op, role, slots):
        cells = next(reader, None)
        need(
            cells is not None
            and len(cells) == len(FIELDS)
            and cells[:4] == [str(row["i"]), str(j), op, role],
            "frame, query or arm order",
        )
        need(
            all(t.isdecimal() and len(t) <= 8 and t == str(int(t)) for t in cells[4:]),
            "canonical counters",
        )
        cost = {k: int(v) for k, v in zip(FIELDS[4:], cells[4:], strict=True)}
        verify_cost(row, j, op, role, cost, slots)
        return cost

    frames = []
    for row in panel:
        _, pso, pos = points(row)
        prep = read(row, -1, "prepare", "source", pso)
        order = ["pso"] * len(pso) + ["pos"] * len(pos)
        order += "rank_before rank_after select uniform_select member_hit member_absent member_hole count_hit count_miss star_hit star_past".split()
        if row["i"] in CROSS:
            order.append("cross_hit")
        requests = []
        for j, op in enumerate(order):
            costs = {role: read(row, j, op, role, pso) for role in ROLES}
            requests.append((row["i"], j, op, costs))
        frames.append((row, prep, requests))
    need(next(reader, None) is None, "unexpected trailing cost row")
    return frames


def check_status(frames, recorded):
    counts = Counter(op for _, _, requests in frames for _, _, op, _ in requests)
    n = sum(counts.values())
    need(
        n == 1154
        and counts["pso"] == 286
        and counts["pos"] == 184
        and counts["cross_hit"] == 2,
        "probe roster",
    )
    need(all(counts[k] == 62 for k in NEGATIVES), "negative cases")
    modes = Counter(row["mode"] for row, _, _ in frames)
    need(modes == {"F": 19, "H": 22, "I": 21}, "layout populations")
    # Validate the recorded admission condition separately from recomputed totals.
    # Only the holder can recheck the actual answers.
    observed = recorded["counts"]
    need(
        recorded["passed"] is True
        and recorded["failures"] == []
        and observed["matches"] == n
        and observed["failed"] == 0
        and observed["cross_unresolved"] == 0,
        "historical answer gate",
    )
    need(
        recorded["frames"] == len(frames)
        and recorded["prepared_by_mode"] == modes
        and observed["negative"] == sum(counts[k] for k in NEGATIVES)
        and observed["requests"] == n
        and observed["prepared_bytes"] == sum(prep["bytes"] for _, prep, _ in frames),
        "observed case mix",
    )
