"""Price ordered primary reads after a layout solver, including shared donors."""
from bisect import bisect_right
from collections import Counter
from itertools import accumulate


def certify(lengths, intervals, call, *, cap=256 << 10, donor=0, feasible_extra=0):
    """Conditional bound when the supplied choice minimizes the uncapped objective.

    lengths are the selected primary payload lengths in logical order.
    Each interval is (inclusive rank, exclusive rank, integer weight per
    thousand). donor is the optimized, weighted, placement-independent
    donor term already in thousandths of a byte. feasible_extra may add
    a separate gap between that relaxation and a feasible donor schedule.
    This function audits the primary charge. The caller must establish
    uncapped optimality and donor feasibility separately.
    """
    def check(value):
        if type(value) is not int or value < 0:
            raise ValueError("expected a nonnegative integer charge")

    for value in (call, cap, donor, feasible_extra):
        check(value)
    if not cap or any(type(n) is not int or not 0 < n <= cap for n in lengths):
        raise ValueError("invalid frame length or cap")
    offsets = list(accumulate(lengths, initial=0))
    loads = Counter()
    primary = runs = overflows = closed = 0
    for first, end, weight in intervals:
        check(first)
        check(end)
        check(weight)
        if not first < end <= len(lengths):
            raise ValueError("invalid nonempty interval")
        primary += weight * (offsets[end] - offsets[first])
        runs += weight
        # A rank ending the interval cannot fund a subsequent cut.
        loads[first] += weight
        loads[end-1] -= weight
        while offsets[end] - offsets[first] > cap:
            cut = bisect_right(offsets, offsets[first] + cap, first + 1, end + 1) - 1
            closed += weight * (offsets[cut] - offsets[first])
            overflows += weight
            first = cut
    load = max(accumulate(loads[k] for k in sorted(loads)), default=0)
    floor = cap - max(lengths, default=0) + 1
    storage = offsets[-1]
    if not overflows * floor <= closed <= min(load * storage, primary):
        raise ValueError("invalid cap certificate")
    base = 1000 * storage + primary + donor + call * runs
    measured = base + call * overflows
    scale = (1000 + load) * floor
    numerator = scale + load * call
    if measured * scale > base * numerator:
        raise ValueError("bound violated")
    return dict(storage=storage, primary=primary, donor=donor, runs=runs, extra_calls=overflows,
                closed=closed, peak_continuation_load=load, lower=base,
                upper=measured + feasible_extra, feasible_extra=feasible_extra,
                fraction=[numerator, scale])
