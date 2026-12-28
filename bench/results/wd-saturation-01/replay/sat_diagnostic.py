"""Reconcile the fields preserved by the accepted Sat8 diagnostic grade."""
from collections import Counter

from sat_schema import ARMS, LENGTHS, equal, exact, json_lines, natural, require

DISPATCH = {"historical_control": 80, "affine_matched_counts": 80,
            "matched_counts": 124, "prefix_floors_only": 36}
SITE = set("policy mode slot answer_check start bag status typed_rows dispatch logical "
           "peak_bytes inverse plus main main_meeting peer_api".split())
BASE = set("rows sources targets pairs rounds events edges ends seeks counts".split())
POST = set("items edge_items end_items reused reused_edges ties free_rounds "
           "bid_cells bid_bytes".split())
RESERVE = {"bid_activations", "bid_steps", "bid_ticks"}
PRICE = set("width root_bound excess_from_totals observed_prefix_excess "
            "conditional_excess independent_full_excess".split())
SAT = set("bid_saturations bid_saturated_first bid_saturated_deliveries "
          "bid_untouched bid_excess".split())
U64 = (1 << 64) - 1


def order():
    labels = [p for a in ARMS for p in (a.replace("meeting", "paired"), a)]
    for ids, http in zip(labels, reversed(labels), strict=True):
        yield ids, "ids"
        yield http, "http"


def strategy_index(policy):
    return ARMS.index(policy.replace("paired", "meeting"))


def excess(events, items, n, m):
    require(1 <= m <= n and items <= events <= n * items, "root capacity")
    if n == 1:
        return [0, 0]
    full, tail = divmod(events - items, n - 1)
    return [max(0, events - m * items), full * (n - m) + max(0, tail - m + 1)]


def check_price(record, arm, x):
    e, u = x["events"], x["items"]
    n = max(x["sources"], x["targets"])
    m = min(n, (n, n, 4, 2)[arm - 4])
    equal([record["root_bound"], record["width"]], [n, m], "cutoff")
    low, high = excess(e, u, n, m)
    equal(record["excess_from_totals"], [low, high], "excess range")
    prefix = natural(record["observed_prefix_excess"], 0, high)
    interval = record["conditional_excess"]
    require(type(interval) is list and len(interval) == 2, "interval shape")
    lo, hi = interval
    equal(lo, max(low, prefix), "conditional lower bound")
    natural(hi, lo, high)
    if record["dispatch"] == "matched_counts":
        equal([lo, hi, record["independent_full_excess"]], [prefix] * 3, "full excess")
    else:
        require(record["independent_full_excess"] is None, "unobserved suffix")
    if arm > 4:
        natural(x["bid_excess"], lo, min(hi, x["reused"]))


def check_ledger(record, arm, x):
    e, u, r = x["events"], x["items"], x["rounds"]
    f, t = x["free_rounds"], x["ties"]
    require(e == u + x["reused"] == r + t and max(f, t) <= r, "round balance")
    require(u == x["edge_items"] + x["end_items"]
            and x["edges"] == x["edge_items"] + x["reused_edges"]
            and x["reused_edges"] <= x["reused"], "posting balance")
    rows, c = x["rows"], x["bid_cells"]
    require(record["peak_bytes"] >= 40*rows + 8*((rows+63)//64) + x["bid_bytes"],
            "allocation lower bound")
    if arm < 4:
        equal(x["seeks"], u, "affine seeks")
        return
    require(x["seeks"] <= u and x["bid_bytes"] > 0, "posting charge")
    a, steps = x["bid_activations"], x["bid_steps"]
    paid = r - f
    require(max(a, u) <= c <= u + x["sources"] + x["targets"]
            and r <= steps <= min(5*r, r+c+a)
            and paid <= x["bid_ticks"] <= 65536*paid, "reserve service")
    check_price(record, arm, x)
    if arm == 4:
        return
    count, first = x["bid_saturations"], x["bid_saturated_first"]
    deliveries = x["bid_saturated_deliveries"]
    require(first <= count <= a and first <= u and count <= deliveries <= e
            and deliveries - first <= x["reused"], "saturation balance")
    post = deliveries - count
    equal(record["after_saturation"], post, "post-saturation deliveries")
    require((count or not post) and count <= min(u, paid + min(paid, t))
            and x["bid_untouched"] <= post <= min(2*f, f+t), "saturation crossings")


def check_site(record, policy, mode, slot):
    arm = strategy_index(policy)
    extra = {"extra"} if slot == 4 else set()
    fields, counters = SITE | extra, BASE.copy()
    if arm >= 2:
        counters |= POST
    if arm >= 4:
        fields |= PRICE
        counters |= RESERVE
    if arm >= 5:
        fields.add("after_saturation")
        counters |= SAT
    exact(record, fields)
    fixed = dict(policy=policy, mode=mode, slot=slot, answer_check="typed_bag", start=1,
                 bag="match", status="ok", typed_rows=LENGTHS[slot-1],
                 main="agree", main_meeting="agree", peer_api="agree")
    if slot == 4:
        fixed["extra"] = "fixed_decline_257"
    equal({k: record[k] for k in fixed}, fixed, "diagnostic assignment")
    allowed = (("historical_control",) if arm < 2 else ("affine_matched_counts",)
               if arm < 4 else ("matched_counts", "prefix_floors_only"))
    require(record["dispatch"] in allowed, "dispatch status")
    require(all(type(record[k]) is bool for k in ("inverse", "plus")), "operator flags")
    natural(record["peak_bytes"], 1, U64)
    x = record["logical"]
    exact(x, counters)
    for value in x.values():
        natural(value, 0, U64)
    require(x["events"] == x["edges"] + x["ends"], "END count")
    if arm >= 2:
        check_ledger(record, arm, x)


def check_comparisons(index):
    for (policy, mode, slot), row in index.items():
        proof = policy.rsplit("-", 1)[-1]
        control = index[proof, mode, slot]
        logical = row["logical"]
        for key in ("sources", "targets", "pairs", "rows", "counts"):
            equal(logical[key], control["logical"][key], "shared scheduling inputs")
        for key in ("inverse", "plus"):
            equal(row[key], control[key], "shared operator flags")
        if strategy_index(policy) == 2:
            for k in ("events", "edges", "rounds"):
                equal(logical[k], control["logical"][k], "equal-event check")
        if mode == "http":
            ids = index[policy, "ids", slot]
            for k in row.keys() - {"mode", "peak_bytes"}:
                equal(row[k], ids[k], "API disagreement")
        if slot == 4:
            other = index[policy, mode, 8]
            for k in logical.keys() - {"rows"}:
                equal(logical[k], other["logical"][k], "demand allocation")
            for k in ("plus", "inverse"):
                equal(row[k], other[k], "demand flags")
        if policy.startswith("main-"):
            equal(logical, control["logical"], "main and trial")


def validate(raw):
    rows = json_lines(raw, 320)
    schedule = ((p, m, i) for p, m in order() for i in range(1, 11))
    index = {}
    for row, key in zip(rows, schedule, strict=True):
        check_site(row, *key)
        index[key] = row
    check_comparisons(index)
    equal(Counter(r["dispatch"] for r in rows), DISPATCH, "diagnostic totals")
    return rows
