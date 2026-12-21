"""Find all integer deadlines with a strict restricted-wait advantage under launch uncertainty."""
from corpus_pack import require


def slack(walls, deadline):
    """Failures never enter the sum. All assigned slots contribute the same uncensored horizon."""
    return sum(max(0, deadline - t) for t in walls)


def knots(walls, exposed, budget, horizon):
    """Include adjacent integers on either side of a fractional budget breakpoint."""
    points = {1, horizon}
    for calls, starts in zip(walls, exposed, strict=True):
        points.update(t for t in calls if 1 <= t <= horizon)
        if not budget or slack(starts, horizon) < budget:
            continue
        low, high = 0, horizon
        while high - low > 1:
            mid = (low + high) // 2
            if slack(starts, mid) < budget:
                low = mid
            else:
                high = mid
        points.update((max(1, low), high))
    return sorted(points)


def intervals(points, values):
    """Join consecutive integer segments with negative signed differences."""
    pieces = []
    for a, b in zip(points, points[1:] + points[-1:]):
        x, y = values[a], values[b]
        if min(x, y) >= 0:
            continue
        if max(x, y) >= 0:
            slope, rem = divmod(y - x, b - a)
            require(not rem, "nonintegral segment")
            if x >= 0:
                a += x // -slope + 1
            else:
                b = a + (-x - 1) // slope
        if pieces and pieces[-1][1] + 1 >= a:
            pieces[-1][1] = b
        else:
            pieces.append([a, b])
    return pieces


def strict_intervals(walls, exposed, budget, horizon):
    """A model can assign all available overhead to either arm's exposed successful requests."""
    require(horizon > 0 and budget >= 0 and len(walls) == len(exposed) == 2, "invalid deadline model")
    grid = knots(walls, exposed, budget, horizon)
    control, treatment = {}, {}
    for h in grid:
        delta = slack(walls[0], h) - slack(walls[1], h)
        control[h] = -delta + min(budget, slack(exposed[0], h))
        treatment[h] = delta + min(budget, slack(exposed[1], h))
    return dict(control=intervals(grid, control), treatment=intervals(grid, treatment))
