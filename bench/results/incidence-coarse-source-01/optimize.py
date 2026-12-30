"""One global byte budget, independently selectable physical layouts."""

from fractions import Fraction


def frontier(frame, choices):
    # One lower convex chain in bytes versus edge-weighted foreground cost.
    line = []
    for p in sorted(choices, key=lambda c: (c.size, c.objective())):
        if line and (line[-1].size == p.size or line[-1].footprint <= p.footprint):
            continue
        while len(line) >= 2 and gain(frame, line[-2], line[-1]) <= gain(
            frame, line[-1], p
        ):
            line.pop()
        line.append(p)
    assert line
    return line


def gain(f, a, b):
    return Fraction(f.n * (a.footprint - b.footprint), b.size - a.size)


def choose(frames, frontiers, capacity):
    order = sorted(
        (-gain(f, a, b), i, j)
        for i, (f, line) in enumerate(zip(frames, frontiers, strict=True))
        for j, (a, b) in enumerate(zip(line, line[1:]))
    )
    chosen = [0] * len(frames)
    left = capacity - sum(line[0].size for line in frontiers)
    if left < 0:
        raise ValueError("minimum exceeds quota")
    dual = None
    for slope, i, j in order:
        if chosen[i] != j:
            continue
        line = frontiers[i]
        extra = line[j + 1].size - line[j].size
        if extra > left:
            if dual is None:
                dual = -slope
            continue
        chosen[i] += 1
        left -= extra
    picks = [v[k] for v, k in zip(frontiers, chosen, strict=True)]
    price = dual if dual is not None else Fraction(0)
    lower = (
        sum(
            min(f.n * p.footprint + price * p.size for p in line)
            for f, line in zip(frames, frontiers, strict=True)
        )
        - price * capacity
    )
    objective = sum(f.n * p.footprint for f, p in zip(frames, picks, strict=True))
    assert 0 < lower <= objective
    return picks, dict(
        frame_budget=capacity,
        remaining=left,
        price=str(price),
        dual_bound=str(lower),
        edge_weighted_bytes=objective,
        gap_upper_ppm=-(-(objective - lower) * 1_000_000 // lower),
    )
