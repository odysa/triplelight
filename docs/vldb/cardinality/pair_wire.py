"""Decode complete four-shape records. No prefix can supply an accepted size."""
from . import java, pair_plan
from audit_pack import require

RETRY = {"slots", "promotions", "probes"}
DIMENSIONS = "triples subjects predicates objects shared"
DIAGONAL = ("first second third members links sources targets companion_edges companions common "
            "role_aliases loops participating right rows")
SQUARE = "members productive left right max_left max_right factors"
TABLE = "accepted distinct promoted probes longest maximum singletons"
INCOMING = "first second members endpoints shared_endpoints roots edges reached right rows"


def unpack(fields, cells):
    return dict(zip(fields.split(), map(java.numeric, cells), strict=True))


def header(cells, power, width):
    domain = unpack(DIMENSIONS + " power width array_bytes", cells)
    n, s, p, o, shared = (domain[k] for k in DIMENSIONS.split())
    require(max(s, p, o) <= n <= 2_000_000_000 and min(s, p, o) >= 1 and shared <= min(s, o)
            and o * o < 1 << 57 and 10 <= power <= 25 and 1 <= width <= 1 << 20
            and (domain["power"], domain["width"]) == (power, width), "unsupported graph or dimensions")
    # Two object sets, four shared-role sets and one predicate set. Bit zero is unused.
    bits = 2 * (1 + o // 64) + 4 * (1 + shared // 64) + 1 + p // 64
    arrays = 8 * (bits + width + (1 << power) + (1 << (power - 7)))
    require(domain["array_bytes"] == arrays <= pair_plan.LIMITS["array_mib"] << 20, "wrong array payload")
    return domain


def diagonal(d, h):
    require(d["members"] <= min(d["first"], d["second"], d["third"])
            and max(d["first"], d["second"], d["third"]) <= h["subjects"]
            and d["sources"] <= d["links"] and d["targets"] <= min(d["links"], h["objects"])
            and d["loops"] + d["role_aliases"] <= min(d["sources"], d["targets"])
            and d["loops"] <= h["shared"] and d["common"] <= min(d["companions"], d["sources"])
            and d["participating"] <= min(d["loops"], d["common"], d["right"])
            and d["right"] <= d["companion_edges"] and d["companions"] <= d["companion_edges"]
            and d["links"] + d["companion_edges"] <= h["triples"]
            and d["rows"] == d["members"] * d["right"], "bad loop product")
    return d


def incoming(a, h, index):
    require(a["members"] <= min(a["first"], a["second"])
            and max(a["first"], a["second"], a["endpoints"], a["roots"]) <= h["subjects"]
            and a["reached"] <= a["shared_endpoints"] <= min(a["endpoints"], h["shared"])
            and max(a["reached"], a["roots"]) <= a["right"] <= a["edges"] <= h["triples"]
            and a["right"] <= a["roots"] * a["reached"] and a["rows"] == a["members"] * a["right"],
            "bad incoming product")
    require(index != 0 or a["members"] == a["first"] == a["second"] == a["endpoints"],
            "single guard discrepancy")
    return a


def square(cells, h):
    a = unpack(SQUARE, cells)
    require(a["productive"] <= min(a["members"], a["left"], a["right"], a["factors"])
            and a["members"] <= h["subjects"] and a["members"] + a["left"] + a["right"] <= h["triples"]
            and a["max_left"] <= min(a["left"], h["objects"])
            and a["max_right"] <= min(a["right"], h["objects"])
            and a["factors"] <= min(a["left"] * a["max_right"], a["right"] * a["max_left"])
            and (a["productive"] == 0) == (a["factors"] == 0), "bad degree account")
    return a


def validate_work(status, row, h, degrees):
    limit = 7 << (h["power"] - 3)
    n = row["accepted"]
    k = row["distinct"]
    p = row["promoted"]
    require(k <= min(limit, n) and p <= min(k, limit // 128) and k + 127 * p <= n <= degrees["factors"]
            and n <= pair_plan.LIMITS["work"] and max(n, row["longest"]) <= row["probes"]
            and row["probes"] <= pair_plan.LIMITS["probes"] + 1, "table work inconsistency")
    if status == "slots":
        require(k == limit, "premature table refusal")
    elif status == "promotions":
        require(p == limit // 128, "premature secondary refusal")
    elif status == "width":
        require(max(degrees["max_left"], degrees["max_right"]) > h["width"], "premature width refusal")
    elif status == "work":
        require(degrees["factors"] > pair_plan.LIMITS["work"], "premature factor refusal")
    require((status == "probes") == (row["probes"] > pair_plan.LIMITS["probes"]), "wrong probe cutoff")


def table(cells, h, degrees):
    status, *body, value = cells
    work = unpack(TABLE, body)
    require(status in RETRY | {"count", "width", "work"}, "unknown table status")
    validate_work(status, work, h, degrees)
    n, k, p, largest, units = (work[t] for t in ("accepted", "distinct", "promoted", "maximum", "singletons"))
    if status != "count":
        require(value == "-" and units == largest == 0, "partial answer after refusal")
        return dict(status=status, rows=None, **work)
    total = java.numeric(value)
    require(degrees["factors"] <= pair_plan.LIMITS["work"]
            and units <= k and (n == 0) == (k == 0) == (largest == 0)
            and (units == k) == (k == n) and units + 2 * (k - units) <= n
            and (largest >= 128) == (p > 0) and largest <= min(degrees["productive"], n)
            and total >= max(n, largest**2, p * 128**2) and (total - n) % 2 == 0
            and n**2 <= total * k and total <= n * largest, "inconsistent second moment")
    return dict(status=status, rows=total, **work)


def decode(raw, *, power=25, width=1 << 20, fixture=False):
    require(raw.endswith(b"\n"), "truncated output")
    lines = iter(raw.decode("ascii").splitlines())

    def take(prefix):
        tag = prefix.split()
        cells = next(lines, "").split()
        require(cells[:len(tag)] == tag, "missing or reordered record")
        return cells[len(tag):]

    h = header(take("H"), power, width)
    if not fixture:
        require(all(h[k] == v for k, v in pair_plan.domain().items()), "different mapped graph")
    batch = str(h["triples"])
    require(take("R 0") == [batch], "incomplete primary scan")
    loop = diagonal(unpack(DIAGONAL, take("D")), h)
    degrees = square(take("S -1"), h)
    first = table(take("T -1"), h, degrees)
    if first["status"] == "count":
        require(first["accepted"] == degrees["factors"], "partial first pass")
    require(take("R 1") == [batch], "incomplete held pass")
    later = [incoming(unpack(INCOMING, take(f"A {i}")), h, i) for i in range(2)]
    halves, extra = [], None
    if fixture or first["status"] in RETRY:
        for i in range(2):
            require(take(f"R {i + 2}") == [batch], "incomplete partition scan")
            require(square(take(f"S {i}"), h) == degrees, "different partition population")
            halves.append(table(take(f"T {i}"), h, degrees))
        if all(r["status"] == "count" for r in halves):
            require(sum(r["accepted"] for r in halves) == degrees["factors"], "missing partition")
            extra = sum(r["rows"] for r in halves)
            if first["status"] == "count":
                require(first["rows"] == extra and first["maximum"] == max(r["maximum"] for r in halves)
                        and all(first[k] == sum(r[k] for r in halves)
                                for k in ("distinct", "singletons", "promoted")), "partition discrepancy")
    require(take("E") == ["4"] and next(lines, None) is None, "missing end or trailing data")
    return dict(domain=h, diagonal=loop, degrees=degrees, primary=first, later=later,
                partitions=halves, partition_sum=extra)
