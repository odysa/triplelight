"""Second exact oracle for witness playback. Materialize every prefix tuple as a control."""

from array import array
from math import prod


def peak(queues, weights):
    """Bill the union of past and current requests, then forget events with no future use."""
    widths = tuple(len(row)+1 for row in queues)
    strides = tuple(prod(widths[:i]) for i in range(len(widths)))
    states = prod(widths)
    # Every axis uses one-based consumed lengths. Absent objects put
    # no bound on the initial orthant or the final orthant.
    untouched = {k: states-1 for k in weights}
    finished = {k: 0 for k in weights}
    for row, width, stride in zip(queues, widths, strides, strict=True):
        firsts, lasts = {}, {}
        for j, step in enumerate(row, 1):
            if step.private or step.scratch:
                raise ValueError("expected atomic immutable-object contacts")
            for k in step.labels:
                firsts.setdefault(k, j)
                lasts[k] = j
        for k, t in firsts.items():
            untouched[k] -= (width-t)*stride
            finished[k] += lasts[k]*stride

    total = sum(w for k, (w, _) in weights.items() if finished[k])
    if total >= 1 << 64:
        raise ValueError("integer range of the full-grid control")
    future = array("Q", [0])*states
    refunded = array("Q", [0])*states
    for k, (w, r) in weights.items():
        if not finished[k]:
            continue
        future[untouched[k]] += w
        refunded[finished[k]] += r

    # Suffix and prefix sums along each coordinate. No budget search,
    # projection, reversible tree or paid-step clipping.
    for stride, width in zip(strides, widths, strict=True):
        period = stride*width
        for start in range(0, states, period):
            for j in range(start+stride, start+period):
                refunded[j] += refunded[j-stride]
            for j in range(start+period-stride-1, start-1, -1):
                future[j] += future[j+stride]

    best = array("Q", [0])*states
    for rank in range(1, states):
        opened = total-future[rank]
        value = total
        for stride, width in zip(strides, widths, strict=True):
            if rank//stride % width:
                src = rank-stride
                value = min(value, max(best[src], opened-refunded[src]))
        best[rank] = value
    return best[-1]
