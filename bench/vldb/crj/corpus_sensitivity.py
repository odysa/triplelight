"""Deterministic exposure and omission diagnostics for one observed A/B sequence."""
from collections import deque
from fractions import Fraction
from math import isqrt

from corpus_order import SECOND
from corpus_pack import require


def omissions(values):
    """Smallest arbitrary deletion and shortest contiguous deletion erasing a signed sum."""
    total = sum(values.values())
    single = [total - max(values.values()), total - min(values.values())] if values else [0, 0]
    if not total:
        return dict(sum_ns=0, fewest_deleted=0, shortest_block=None, single_deletion_range_ns=single)
    sign = 1 if total > 0 else -1
    target = abs(total)
    ranked = sorted(values, key=lambda k: -sign * values[k])
    removed = 0
    for count, key in enumerate(ranked, 1):
        removed += sign * values[key]
        if removed >= target:
            break

    # Prefix sums on the original order. A later prefix at or below an
    # earlier one dominates it for all future right endpoints.
    queue = deque([(0, 0)])
    prefix = 0
    best = (len(values) + 1, 0, 0)
    for end, v in enumerate(values.values(), 1):
        prefix += sign * v
        while queue and prefix - queue[0][1] >= target:
            start, _ = queue.popleft()
            best = min(best, (end - start, start, end))
        while queue and queue[-1][1] >= prefix:
            queue.pop()
        queue.append((end, prefix))
    keys = list(values)
    length, start, end = best
    require(length >= count and length <= len(keys), "invalid influence bounds")
    return dict(sum_ns=total, fewest_deleted=count, first_ten=ranked[:min(count, 10)],
                shortest_block=dict(slots=length, first=keys[start], last=keys[end - 1]),
                single_deletion_range_ns=single)


def stalls(samples, rate):
    """Upper bound on exposure to recorded reads at a hypothetical service floor in bytes/s."""
    if not rate:
        return sum(t for t, b in samples if b)
    return sum(min(t, b * SECOND // rate) for t, b in samples if b)


def read_bounds(control, candidate):
    """A nonnegative stall can be removed independently from each positive-read clock."""
    require(len(control) == len(candidate), "different read cohorts")
    delta = sum(t for t, _ in candidate) - sum(t for t, _ in control)
    envelope = {mib: [delta - stalls(candidate, mib << 20), delta + stalls(control, mib << 20)]
                for mib in (0, 1, 10, 100, 1000)}
    floor = None
    if delta:
        adverse = [(t, b) for t, b in (control if delta < 0 else candidate) if b]
        low, high = -1, sum(b for _, b in adverse) * SECOND // abs(delta) + 1
        while low + 1 < high:
            mid = (low + high) // 2
            if stalls(adverse, mid) < abs(delta):
                high = mid
            else:
                low = mid
        floor = high
    return dict(n=len(control), observed_delta_ns=delta, adjusted_delta_ns_by_mib_s=envelope,
                minimum_bytes_per_s_for_same_strict_sign=floor)


def slot_floor(a, b, delta):
    """Single-pair specialization. Only stalls on the originally slower arm can erase its loss."""
    if not delta:
        return None
    count = a.read_bytes if delta < 0 else b.read_bytes
    return count * SECOND // abs(delta) + 1 if count else 0


def charge_ceiling(pair):
    return min((run.post_budget[1] // run.restarts for run in pair if run.restarts), default=0)


def restart_sensitivity(http, ids):
    """Condition on shared nonrestart work and bounded extra complete-body validation cost."""
    require(list(http.slots) == list(ids.slots), "interface order")
    common = extra_http = extra_ids = shared_slots = 0
    for k, a in http.slots.items():
        b = ids.slots[k]
        if a.body_bytes and a.body_bytes == b.body_bytes and a.status == b.status:
            common += a.body_bytes
            shared_slots += 1
        else:
            extra_http += a.body_bytes or 0
            extra_ids += b.body_bytes or 0
    h0, h1 = http.post_budget
    i0, i1 = ids.post_budget
    extra = http.restarts - ids.restarts
    result = dict(common_slots=shared_slots, equal_status_and_length_bytes=common, http_other_bytes=extra_http,
                  ids_other_bytes=extra_ids, extra_http_restarts=extra, residual_gap_ns=[h0 - i1, h1 - i0])
    if not common or extra <= 0:
        return result
    upper = charge_ceiling((http, ids))
    bounds = {}
    # Charge only the unclocked gap after receipt construction. V <= both
    # budgets. Cap the exclusive work using V times the relative byte volume.
    cap = min(h1, i1)
    for alpha in (0, 1, 2, 4, 8, 16):
        lower_ns = max(0, h0 - i1 - alpha * cap * extra_http // common)
        upper_ns = h1 - i0 + alpha * cap * extra_ids // common
        lo, hi = (lower_ns + extra - 1) // extra, min(upper_ns // extra, upper)
        bounds[alpha] = [lo, hi] if lo <= hi else None
    result.update(common_restart_ns_unrestricted_other_work=[0, upper],
                  common_restart_ns_by_validation_factor=bounds)
    return result


def ppm(squared):
    """Floor a positive square root in millionths without floating-point threshold decisions."""
    return isqrt(squared.numerator * 10**12 // squared.denominator)


def orientation(pairs, active, static):
    """Opposing-order diagnostic on typed answers common to all four runs."""
    ids, http = pairs["ids"], pairs["http"]
    rows = {}
    joint = {}
    for k in ids[0].slots:
        a, b, c, d = (run.slots[k] for run in (*ids, *http))
        if any(r.status != "ok" for r in (a, b, c, d)):
            continue
        x = Fraction(a.meter_ns, b.meter_ns)
        y = Fraction(c.meter_ns, d.meter_ns)
        joint[k] = x * y
        rows[k] = dict(ids_ratio_ppm=ppm(x*x), http_ratio_ppm=ppm(y*y), combined_ppm=ppm(x*y),
                       ids_over_http_factor_ppm=ppm(x/y), no_reads=not any(r.read_bytes for r in (a, b, c, d)))
    targeted = {k: rows[k] for k in active if k in rows}
    outside = [k for k in rows if k not in active]

    def sensitivity(keys):
        # A diagnostic distribution of absolute multiplicative shifts.
        # No repeated random assignment or sampling interpretation is implied.
        bounds = sorted(max(joint[k], 1 / joint[k]) for k in keys)
        summary = {}
        for p in (50, 95, 99, 100) if bounds else ():
            gamma2 = bounds[(p * len(bounds) - 1) // 100]
            summary[p] = dict(gamma_ppm=ppm(gamma2), active_above=[k for k in targeted if joint[k] > gamma2],
                              active_below=[k for k in targeted if 1 / joint[k] > gamma2])
        return dict(n=len(keys), zero_reads=sum(rows[k]["no_reads"] for k in keys),
                    both_faster=sum(all(x.slots[k].meter_ns > y.slots[k].meter_ns for x, y in pairs.values())
                                    for k in keys),
                    both_slower=sum(all(x.slots[k].meter_ns < y.slots[k].meter_ns for x, y in pairs.values())
                                    for k in keys), shifts=summary)

    controls = dict(outside=sensitivity(outside), no_site=sensitivity([k for k in outside if not static[k]["sites"]]),
                    c2rpqs_without_both=sensitivity([k for k in outside if k.startswith("c2rpqs/")
                                                    and all(not s.endswith("/both") for s in static[k]["sites"])]))
    return dict(common=len(rows), active=targeted, controls=controls), rows


def intervening(main, observer, candidate, active, static):
    """Vary a hypothetical untreated IDS time independently between the two earlier meters."""
    require(list(main.slots) == list(observer.slots) == list(candidate.slots), "observer alignment")
    clocks = {}
    for k in main.slots:
        a, b, c = (r.slots[k] for r in (main, observer, candidate))
        if a.status == b.status == c.status == "ok":
            clocks[k] = (a.meter_ns, b.meter_ns, c.meter_ns)

    def aggregate(keys):
        low = high = better = worse = 0
        for k in keys:
            a, b, c = clocks[k]
            low += min(a, b)
            high += max(a, b)
            better += c < min(a, b)
            worse += c > max(a, b)
        sums = [sum(clocks[k][i] for k in keys) for i in range(3)]
        limit = None
        if low > sums[2]:
            limit = Fraction(low, sums[2])
        if sums[2] > high:
            limit = Fraction(sums[2], high)
        return dict(n=len(keys), faster_than_both=better, slower_than_both=worse, other=len(keys) - better - worse,
                    meter_sums_ns=sums, reference_range_ns=[low, high],
                    delta_ns=[sums[2] - high, sums[2] - low],
                    strict_sign_until_factor=limit.as_integer_ratio() if limit else None)

    return dict(all=aggregate(list(clocks)), active=aggregate([k for k in clocks if k in active]),
                outside=aggregate([k for k in clocks if k not in active]),
                no_site=aggregate([k for k in clocks if not static[k]["sites"]]))
