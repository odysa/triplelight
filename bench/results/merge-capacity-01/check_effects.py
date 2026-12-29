"""Independent timing arithmetic from single-call clocks, without the acquisition reducer."""

from decimal import Decimal, localcontext
from math import isclose, prod


def require(value, name):
    if not value:
        raise ValueError("independent calculation differs for "+name)


def agrees(value, expected, label):
    require(isclose(value, expected, rel_tol=2e-14, abs_tol=0), label)


def ratio(rows):
    return prod(a for a, _ in rows), prod(b for _, b in rows)


def mean(rows):
    # One decimal root of the integer product. The acquisition used floating logs.
    numerator, denominator = ratio(rows)
    with localcontext() as context:
        context.prec = 50
        return float((Decimal(numerator)/Decimal(denominator)) ** (Decimal(1)/len(rows)))


def distribution(rows, summary):
    n, d = ratio(rows)
    sign = "higher" if n > d else "lower" if n < d else "equal"
    require(summary["n"] == len(rows) == 16 and summary["direction"] == sign, "aggregate sign")
    require(summary["wins"] == sum(a < b for a, b in rows)
            and summary["ties"] == sum(a == b for a, b in rows)
            and summary["losses"] == sum(a > b for a, b in rows), "sign counts")
    agrees(summary["ratio"], mean(rows), "geometric mean")
    ordered = sorted(a/b for a, b in rows)
    agrees(summary["best"], ordered[0], "minimum")
    agrees(summary["worst"], ordered[-1], "maximum")
    agrees(summary["median"], (ordered[7]+ordered[8])/2, "middle pair")
    for i, (a, b) in enumerate(rows):
        agrees(summary["by_block"][i], a/b, "block ratio")
        agrees(summary["omit_block"][i], mean(rows[:i]+rows[i+1:]), "block omission")
    for j in range(4):
        i = j*4
        agrees(summary["cycles"][j], mean(rows[i:i+4]), "cycle")
        agrees(summary["omit_cycle"][j], mean(rows[:i]+rows[i+4:]), "cycle omission")


def verify(calls, pairs, report):
    """Rebuild every paired total and interaction from the three consecutive ID readings."""
    frames = {}
    for i in range(0, len(calls), 3):
        a, b, c = calls[i:i+3]
        if a["phase"] != "timed":
            continue
        require([a["role"], b["role"], c["role"]] == ["prior", "target", "repeat"]
                and all(r["slot"] == a["slot"] and r["credit_ns"] == r["ns"] for r in (a, b, c)),
                "frame credits")
        arm, cell = a["arm"], (a["panel"], a["cache_mb"])
        values = [a["ns"], b["ns"], c["ns"], a["ns"]+b["ns"], a["ns"]+b["ns"]+c["ns"]]
        for name, value in zip(("prior", "target", "repeat", "prior_target", "all"), values, strict=True):
            key = (*cell, name)
            key_slot = (key, a["block"], arm)
            require(key_slot not in frames, "duplicate frame")
            frames[key_slot] = value, a["slot"]
    require(len(frames) == 1440 and len(pairs) == 720, "coverage")
    totals = {}
    for row in pairs:
        key = (row["panel"], row["cache_mb"], row["measure"])
        block = row["block"]
        clocks = totals.setdefault(key, [])
        fo, f = frames[key, block, "FO"]
        oo, o = frames[key, block, "OO"]
        require(block == len(clocks) and (row["first_slot"], row["second_slot"]) == tuple(sorted((f, o)))
                and row["first"] == ("FO" if f < o else "OO")
                and (fo, oo, fo-oo) == (row["FO"], row["OO"], row["FO_minus_OO"]), "paired clocks")
        clocks.append((fo, oo))
    for r in report["contrasts"]:
        key = (r["panel"], r["cache_mb"], r["measure"])
        values = totals[key]
        distribution(values, r)
        x, y = sum(a for a, _ in values), sum(b for _, b in values)
        require(x-y == r["total_delta_ns"], "summed delta")
        agrees(r["pooled"], x/y, "pooled clocks")
        for arm in ("FO", "OO"):
            other = "OO" if arm == "FO" else "FO"
            subset = [pair for i, pair in enumerate(values) if frames[key, i, arm][1] < frames[key, i, other][1]]
            local = r["first"][arm]
            require(local["n"] == len(subset) == 8 and local["losses"] == sum(a > b for a, b in subset),
                    "first-arm balance")
            agrees(local["ratio"], mean(subset), "first-arm mean")
    for r in report["crossings"] + report["controls"]:
        top, bottom = totals[tuple(r["numerator"])], totals[tuple(r["denominator"])]
        distribution([(a*d, b*c) for (a, b), (c, d) in zip(top, bottom, strict=True)], r)
