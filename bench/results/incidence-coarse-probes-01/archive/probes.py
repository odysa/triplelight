"""Source-only construction of hit, miss and interval probes, then paired fresh calls."""

from bisect import bisect_left

from schedule import points, readers, require, token
from source import Oracle, Source

access, wire = readers()


def different(sorted_keys, first, count):
    """First missing integer at or above the first key, falling back to zero on overflow."""
    low = sorted_keys[first]
    delta = bisect_left(range(count), 1, key=lambda i: sorted_keys[first + i] - low - i)
    return (low + delta) & ((1 << 64) - 1)


def common(a, b):
    """Use a bounded intersection pilot on source object axes only."""
    smaller, larger = (a, b) if a.g <= b.g else (b, a)
    for x in range(min(smaller.g, 256)):
        o = smaller.o[x]
        if larger.lookup(o) is not None:
            return o
    return None


def window(n, i):
    lo = max(0, min(i - 63, n - 127))
    return lo, min(lo + 127, n)


def prepare(fd, row, partner):
    meter = wire.Image(fd)
    a = Oracle(meter, row["p"])
    require((a.n, a.g) == (row["n"], row["g"]), "source dimensions")
    i, forward, reverse = points(row)
    x = a.f[i]
    s, o = a.s[i], a.o[x]
    k = a.rank(x, i)
    require(a.select(x, k) == i, "point inversion")
    u = int(token(row, "/label"), 16) % a.g
    requests = [("pso", [j]) for j in forward] + [("pos", [j]) for j in reverse]
    requests.extend(
        [
            ("rank_before", [x, i]),
            ("rank_after", [x, i + 1]),
            ("select", [x, k]),
            ("uniform_select", [u, a.degree(u) // 2]),
            ("member_hit", [s, o]),
            ("member_absent", [s, different(a.o, 0, a.g)]),
        ]
    )
    first = bisect_left(a.s, s)
    stop = bisect_left(a.s, s + 1, first)
    if stop - first < a.g:
        hole = bisect_left(range(stop - first), 1, key=lambda j: a.f[first + j] - j)
        requests.append(("member_hole", [s, a.o[hole]]))
    lo, hi = window(a.n, i)
    requests.append(("count_hit", [o, lo, hi]))
    if a.g > 1:
        j = a.select((x + 1) % a.g, 0)
        z = a.rank(x, j)
        end = a.select(x, z) if z < a.degree(x) else a.n
        require(j < end, "empty negative range")
        requests.append(("count_miss", [o, j, min(j + 127, end)]))
    else:
        requests.append(("count_empty", [o, i, i]))
    total = len(a.local(o, lo, hi)) * a.degree(x)
    requests.extend(
        [("star_hit", [o, lo, hi, total - 1]), ("star_past", [o, lo, hi, total])]
    )
    if partner is not None:
        b = Oracle(meter, partner)
        center = common(a, b)
        if center is None:
            requests.append(("cross_unresolved", [o, lo, hi, 0]))
        else:
            key = a.lookup(center)
            slot = a.select(key, a.degree(key) // 2)
            lo, hi = window(a.n, slot)
            product = len(a.local(center, lo, hi)) * b.degree(b.lookup(center))
            requests.append(("cross_hit", [center, lo, hi, product // 2]))
    return requests, meter.report()


def execute(a, b, op, args):
    if op in ("pso", "pos"):
        return a.at(op, *args)
    if op.startswith("rank_"):
        return a.rank(*args)
    if op in ("select", "uniform_select"):
        return a.select(*args)
    if op.startswith("member_"):
        return a.member(*args)
    if op.startswith("count_"):
        if isinstance(a, Oracle):
            return len(a.local(*args))
        _, left, right = a.interval(*args)
        return right - left
    require(op.startswith(("star_", "cross_")), "unknown operation")
    return a.star(b, *args) if isinstance(a, Oracle) else access.star(a, b, *args)


def attempt(fd, role, row, partner, op, args):
    meter = wire.Image(fd)
    reader = {"oracle": Oracle, "seg": Source, "coarse": access.Reader}[role]
    try:
        a = reader(meter, row["p"])
        require((a.n, a.g) == (row["n"], row["g"]), "frame dimensions")
        if role == "coarse":
            require(
                (a.mode, a.b, a.r) == (row["mode"], row["b"], row["R"]),
                "frame geometry",
            )
        b = reader(meter, partner) if op.startswith("cross_") else a
        result = {"value": execute(a, b, op, args)}
    except (ValueError, IndexError, ArithmeticError, OSError) as exc:
        result = {"error": type(exc).__name__ + " " + str(exc)[:160]}
    return result | {"cost": meter.report()}


def run(raw, encoded, row, partner):
    requests, prep = prepare(raw, row, partner)
    records = []
    for op, args in requests:
        trial = dict(op=op, args=args)
        for arm in ("oracle", "seg", "coarse"):
            trial[arm] = attempt(
                encoded if arm == "coarse" else raw, arm, row, partner, op, args
            )
        records.append(trial)
    return dict(i=row["i"], partner=partner, prepared=prep, records=records)
