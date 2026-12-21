"""Coordinate capped POS primary reads with already chosen OSP donor batches."""

from bisect import bisect_right
from itertools import accumulate
from pathlib import Path
import sys

from demand_model import DONOR_LIMIT, PRIMARY_LIMIT, REFERENCE, require
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packed_study"))
from interval_bound import certify


def split(offsets, first, end, cap, locked=()):
    """Take the longest prefix ending outside the interior of a locked donor batch."""
    while offsets[end] - offsets[first] > cap:
        cut = bisect_right(offsets, offsets[first] + cap, first + 1, end + 1) - 1
        while cut in locked:
            cut -= 1
        require(cut > first, "a primary unit exceeds the read cap")
        yield cut
        first = cut


def cost(case, selected, lengths, spans, donor, reuse, *, cap=PRIMARY_LIMIT - DONOR_LIMIT):
    """Price independent caps, forced boundaries and an alternative preserving entire donor groups."""
    call = case.limits.call
    prior = certify(lengths, spans, call, donor=donor)
    charge = certify(lengths, spans, call, donor=donor, cap=cap)
    width = max(max(lengths, default=0), case.limits.group * REFERENCE)
    require(width <= cap, "cannot guarantee a whole donor batch")
    offsets = list(accumulate(lengths, initial=0))
    extra = lost = closed = aligned = 0
    for first, end, weight in spans:
        if offsets[end] - offsets[first] <= cap:
            continue
        cuts = set(split(offsets, first, end, cap))
        extra += weight * len(cuts)
        ranks = range(first, end)
        plan = list(case.batches(selected, ranks, reuse=reuse))
        locked = {i for a, b, _ in plan for i in range(a + 1, b)}
        if locked & cuts:
            constrained = case.batch_charge(selected, ranks, reuse=reuse, cuts=cuts)
            if reuse:
                require(case.greedy_charge(selected, ranks, reuse=True, cuts=cuts) == constrained,
                        "longest-prefix carry disagrees with optimum")
            penalty = constrained - sum(price for _, _, price in plan)
            require(penalty >= 0, "forced cuts improved a shortest path")
            lost += weight * penalty
        for cut in split(offsets, first, end, cap, locked):
            closed += weight * (offsets[cut] - offsets[first])
            aligned += weight
            first = cut
    load = charge["peak_continuation_load"]
    floor = cap - width + 1
    require(extra == charge["extra_calls"] and extra <= aligned and
            aligned * floor <= closed <= min(charge["primary"], load * charge["storage"]),
            "invalid aligned read certificate")
    scale = (1000 + load) * floor
    numerator = scale + load * call
    preserving = charge["lower"] + call * aligned
    require(preserving * scale <= charge["lower"] * numerator, "violated approximation bound")
    return dict(lower=charge["lower"], upper=min(preserving, charge["upper"] + lost),
                runs=charge["runs"], extra=extra, primary_cap=cap, forced_penalty=lost,
                aligned_extra=aligned, continuations=load, fraction=[numerator, scale],
                independent_256k=dict(extra=prior["extra_calls"], upper=prior["upper"]))
