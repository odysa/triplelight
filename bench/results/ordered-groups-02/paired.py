"""Reversed-order and position sensitivity. All loss decisions use exact fractions."""

from decimal import Decimal, localcontext
from fractions import Fraction
from math import prod

from receipts import BLOCKS, ROSTERS, request_order, require, schedule

SLOTS = {(api, arm, b): pos for stage, api, arm, b, pos in schedule() if stage == "timed"}
REQUESTS = [dict(zip(request_order("timed", b), range(160), strict=True)) for b in BLOCKS]
THRESHOLD = Fraction(21, 20)


def root(fraction, power):
    with localcontext() as ctx:
        ctx.prec = 36
        value = Decimal(fraction.numerator) / fraction.denominator
        if power == 2:
            return ctx.sqrt(value)
        if power == 4:
            return ctx.sqrt(ctx.sqrt(value))
        return value ** (Decimal(1) / power)


def mean_ratio(values):
    """Use decimal geometric means for display, rational products for tests."""
    return root(prod(values, start=Fraction(1)), len(values))


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    require(n in (4, 8, 16), "wrong conditional median denominator")
    return (Fraction(ordered[n // 2 - 1]) + ordered[n // 2]) / 2


def fourth_power(products):
    """The log-scale median of eight square roots, raised to the fourth."""
    require(len(products) == 8 and min(products) > 0, "incomplete roster pairs")
    low, high = sorted(products)[3:5]
    return low * high


def subset(values, labels, tag, n):
    selected = [v for v, k in zip(values, labels, strict=True) if tag == k]
    require(len(selected) == n, "unbalanced positions")
    return median(selected)


def profile(api, pair, key, ratios):
    """Fold a query's sixteen block ratios into eight same-roster contrasts."""
    require(len(ratios) == 16 and min(ratios) > 0, "invalid query ratios")
    a, z = pair
    slots = [SLOTS[api, a, b] for b in BLOCKS]
    before = [slots[b] < SLOTS[api, z, b] for b in BLOCKS]
    indices = [row[key] for row in REQUESTS]
    products, order = [], []
    for j in ROSTERS:
        b = 2 * j
        require(
            before[b] != before[b + 1]
            and indices[b] == indices[b + 1]
            and slots[b] + slots[b + 1] == 3
            and SLOTS[api, z, b] + SLOTS[api, z, b + 1] == 3,
            "unmatched reversal",
        )
        early, late = ratios[b : b + 2][:: 1 if before[b] else -1]
        products.append(early * late)
        order.append(early / late)

    matched = fourth_power(products)
    order_shift = fourth_power(order)
    early = subset(ratios, before, True, 8)
    late = subset(ratios, before, False, 8)
    ordinary = median(ratios)
    row = dict(
        median_ratio=ordinary,
        paired_ratio=root(matched, 4),
        paired_loss=int(matched > 1),
        paired_severe=int(matched > Fraction(81, 16)),
        adverse_pairs=sum(v > 1 for v in products),
        earlier=early,
        later=late,
        both_orders_loss=int(min(early, late) > 1),
        order_ratio=root(order_shift, 4),
        order_above_band=int(order_shift > THRESHOLD**4),
        order_below_band=int(order_shift < THRESHOLD**-4),
        **{f"r{j}": root(p, 2) for j, p in enumerate(products)},
    )
    for label, tags in (
        ("arm_position", slots),
        ("request_quarter", [i // 40 for i in indices]),
        ("form_slot", [i % 4 for i in indices]),
    ):
        row.update({f"{label}_{k}": subset(ratios, tags, k, 4) for k in range(4)})
    return row


def counts(rows):
    """Count forms, keeping ties separate from strict sign reversals."""
    require(len(rows) == 160, "missing positional profiles")
    raw = {i for i, r in enumerate(rows) if r["median_ratio"] > 1}
    matched = {i for i, r in enumerate(rows) if r["paired_loss"]}
    both = {i for i, r in enumerate(rows) if r["both_orders_loss"]}
    shifted = {i for i, r in enumerate(rows) if r["order_above_band"] or r["order_below_band"]}
    result = dict(
        requests=len(rows),
        raw_loss=len(raw),
        paired_loss=len(matched),
        raw_only=len(raw - matched),
        paired_only=len(matched - raw),
        both_orders_loss=len(both),
        paired_and_both_orders_loss=len(matched & both),
        all_eight_loss=sum(r["adverse_pairs"] == 8 for r in rows),
        paired_severe=sum(r["paired_severe"] for r in rows),
        earlier_loss=sum(r["earlier"] > 1 for r in rows),
        later_loss=sum(r["later"] > 1 for r in rows),
        opposite_signs=sum(
            min(r["earlier"], r["later"]) < 1 < max(r["earlier"], r["later"]) for r in rows
        ),
        order_above_band=sum(r["order_above_band"] for r in rows),
        order_below_band=sum(r["order_below_band"] for r in rows),
        paired_loss_outside_order_band=len(matched & shifted),
    )
    for label in ("arm_position", "request_quarter", "form_slot"):
        columns = [f"{label}_{k}" for k in range(4)]
        medians = [[r[k] for k in columns] for r in rows]
        for k in columns:
            result[k + "_loss"] = sum(r[k] > 1 for r in rows)
        result[label + "_all_loss"] = sum(min(v) > 1 for v in medians)
        result[label + "_opposite_signs"] = sum(min(v) < 1 < max(v) for v in medians)
    return result


def centers(ratios, row):
    """Change the midpoint rule first, grouping into matched rosters last."""
    require(len(ratios) == 16 and min(ratios) > 0, "center denominator")
    low, high = sorted(ratios)[7:9]
    ordinary = (low + high) / 2
    product = low * high
    require(ordinary == row["median_ratio"], "ordinary median mismatch")
    require(product <= ordinary**2, "geometric mean exceeds arithmetic mean")
    return dict(
        arithmetic=ordinary,
        pooled_log=root(product, 2),
        matched_log=row["paired_ratio"],
        arithmetic_loss=int(ordinary > 1),
        pooled_log_loss=int(product > 1),
        matched_log_loss=row["paired_loss"],
    )


def transitions(rows):
    """Summarize how each change of estimand affects the loss counts."""
    require(len(rows) == 160, "missing center estimates")
    ordinary, pooled, matched = (
        {i for i, r in enumerate(rows) if r[k]}
        for k in ("arithmetic_loss", "pooled_log_loss", "matched_log_loss")
    )
    require(pooled <= ordinary, "impossible change of midpoint")
    return dict(
        forms=len(rows),
        arithmetic=len(ordinary),
        pooled_log=len(pooled),
        matched_log=len(matched),
        arithmetic_to_pooled_removed=len(ordinary - pooled),
        pooled_to_matched_removed=len(pooled - matched),
        pooled_to_matched_added=len(matched - pooled),
        all_three=len(ordinary & pooled & matched),
    )
