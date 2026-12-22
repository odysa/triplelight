"""Predict native ordered lookups without consulting any measured query counters."""

from collections import Counter
from typing import NamedTuple

from . import role_hull_profile as hull, role_lookup as lookup
from . import role_payment_profile as split, role_probe_book as books
from .role_costs import require

HULL = ("skipped", "legacy", "clamped", "scheduled_skipped", "scheduled_clamped")
TABLE = ("codes", "directories", "roots", "nodes", "logical_bytes")
CLASSES = ("filtered", "clear", "edge_miss", "edge_hit", "middle_miss", "middle_hit", "multiple", "long_axis")
ZONES = ("under", "zero", "normal", "last", "over")
PAYMENTS = ("comparisons", "probes", "exact")
BITS = ("examined", "different", "resolved", "remaining")


def select(source, keys):
    return {k: source[k] for k in keys}


class Prediction(NamedTuple):
    changed: dict
    extra: dict
    counts: Counter


def projection(data, table):
    if table:
        books.Book("dense", table)
    for family, label, key, work, _ in hull.quotes(data, table):
        extra = dict(hull=select(work, HULL))
        if table:
            extra["decision_table"] = dict(bytes=len(table), **select(work, TABLE))
        yield (family, label, key), Prediction(select(work, PAYMENTS), extra, work)


def byte_setup(history, meter):
    total = 0
    prepared = 0
    for axis in ("source_limit", "target_limit"):
        k = history[axis]
        if not history["wide"] and 1 <= k <= 16:
            total += 1
            prepared += k + 2
    return dict(
        **select(meter, CLASSES),
        zones=[meter[name] for name in ZONES],
        axes=total,
        setup_id_reads=prepared,
        descriptor_bytes=64,
    )


def byte_prices():
    """Translate the separately measured singleton classes to both ablations."""
    split.data.prior.previous.verify(split.data.prior.previous.payload())
    for family, label, key, work, fees in split.prices():
        base = select(fees, split.PHASES)
        base.update(
            comparisons=work["comparisons"] + work["edge_different"] + work["edge_resolved"],
            probes=work["probes"] + work["middle_different"] + work["middle_resolved"],
            exact=work["prior_exact"],
        )
        refined = select(fees, split.PHASES) | select(work, PAYMENTS)
        require(
            base["comparisons"] + base["probes"] == work["original"]
            and refined["comparisons"] + refined["probes"] == work["tests"]
            and base["exact"] == refined["exact"] + work["middle_resolved"],
            "inconsistent ID price",
        )
        yield (family, label, key), base, refined, work, fees


def byte_columns(history, work, fees, price, residual):
    changes = dict(hull=select(work, HULL), bytes_filter=byte_setup(history, work))
    if residual:
        changes["residue"] = select(work, BITS)
    costs = Counter(price)
    costs.update(changes["hull"])
    costs.update(select(work, CLASSES))
    costs.update(select(work, ZONES))
    costs.update(
        calls=work["calls"],
        axes=changes["bytes_filter"]["axes"],
        setup_id_reads=changes["bytes_filter"]["setup_id_reads"],
        original_hull=work["control"],
        wide=history["wide"],
    )
    if residual:
        costs.update(changes["residue"])
        costs.update(high_only=fees["high_only"], uses_low=fees["uses_low"])
    return Prediction(price, changes, costs)


def index(arms, grid, table):
    result = {}
    masked = [arm for arm in arms if arm in ("hull", "dense-hull")]
    if masked:
        data = hull.pulses.payload()
        hull.pulses.verify(data)
        for arm in masked:
            require(arm != "dense-hull" or table, "missing immutable table")
            result[arm] = dict(projection(data, table if arm == "dense-hull" else b""))
    if remaining := set(arms).difference(masked):
        result.update((arm, {}) for arm in remaining)
        require(remaining <= {"byte-hull", "residue"}, "unknown classification rule")
        for token, base, refined, work, fees in byte_prices():
            family, label, key = token
            item = grid[("star/" if key[-1] else "plus/") + label]
            require(family == item["family"], "wrong family")
            for arm in remaining:
                bit = arm == "residue"
                result[arm][token] = byte_columns(
                    item["traffic"][key], work, fees, refined if bit else base, bit
                )
    require(all(len(t) == 2208 for t in result.values()), "wrong prediction coverage")
    return result


def expected(item, key, price):
    finger, _, _ = lookup.prediction(item, key, "finger")
    work = finger | price.changed
    current = price.counts
    require(
        sum(work.get(k, 0) for k in split.PHASES) == current["calls"] == item["traffic"][key]["leaders"]
        and work["exact"] <= work["probes"]
        and work["boundary"] == finger["boundary"]
        and work["empty"] == finger["empty"],
        "incorrect lookup or leader partition",
    )
    if "bytes_filter" in price.extra:
        charges = price.extra["bytes_filter"]
        require(
            sum(charges["zones"]) == charges["filtered"]
            and charges["filtered"] + charges["long_axis"] + work["empty"] == current["calls"],
            "incorrect filter partition",
        )
    else:
        require(
            current["finger"] == finger["comparisons"] + finger["probes"]
            and work["comparisons"] + work["probes"] + current["gain"]
            == current["baseline_comparisons"] + current["baseline_probes"],
            "different comparison trajectory",
        )
    return finger, work
