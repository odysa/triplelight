"""Exhaust all narrow schedules, then solve every critical mask by arbitrary opaque pivots."""

from collections import Counter
import json

from . import role_leaf as leaf, role_live_hull as live, role_probe_book as books
from . import role_regret_profile as prices
from .role_costs import require


def budgets(n, m):
    dynamic, finger, clipped = prices.paths(n, m)
    values = []
    for y in range(2 * m + 1):
        # At an internal query all original dynamic ranks have a fixed order.
        # At y=0 after dropping a prefix, the true dynamic cost is at least 3.
        a = prices.gap(dynamic, y + 2 * (n - m)) if y or m == n else 3
        b = prices.gap(finger, y)
        c = prices.gap(clipped, y)
        require(c == len(books.clipped(n, m, y)) and c <= a, "Clipped bound")
        values.append((min(a, b + 2), c))
    return values


def check(dense, clip, n, m):
    costs = budgets(n, m)
    k = m // 2
    critical = [(y, cap, c) for y, (cap, c) in enumerate(costs) if c > cap]
    require(critical == ([(2 * k + 1, 5, 6)] if leaf.shape(n, m) else []), "bad span cases")
    require(bool(critical) == (dense.book.root(n, m) is not None), "original rule")
    masks = (1 << (m - 2)) - 1
    result = Counter(shapes=1, masks=masks)
    if not critical:
        return result

    result["exposed"] = masks
    result["critical_shapes"] = 1
    thresholds = [a for a, _ in costs]
    pivots = books.clipped(n, m, 2 * k + 1)[2:]
    dynamic, finger, _ = prices.paths(n, m)
    require([dynamic[n - m + i] for i in pivots] == [3, 4, 5, 6] and finger[k] == 3, "pivot deadlines")
    for sub in range(1, masks + 1):
        mask = 1 | (sub << 1) | (1 << (m - 1))
        forced = leaf.forced(n, m, mask)
        require(leaf.full_leaf(mask, 1, m - 1, k, pivots) == forced, "different path test")
        price = len(clip.query(n, m, 2 * k + 1, mask).path)
        require((price == 6) == forced, "center depth")
        require(leaf.low_is_feasible(mask, thresholds) != forced, "low-key optimum")
        chosen = dense if forced else clip
        result["forced"] += int(forced)
        for y, (cap, _) in enumerate(costs):
            path = live.validate(chosen, n, m, y, mask)
            require(len(path.path) <= cap, "dearer than an individual deadline")
            if y in (0, 1):
                require(len(path.path) == 1 + int(forced), "nonminimal first-key cost")
            result["outcomes"] += 1
    return result


def main():
    dense, clipped = live.Hull(books.generate("dense")), live.Hull(b"")
    total, selected = Counter(), {}
    for n in range(3, 17):
        for m in range(3, n + 1):
            checked = check(dense, clipped, n, m)
            total.update(checked)
            if checked["critical_shapes"]:
                selected[f"{n},{m}"] = [checked["masks"], checked["forced"]]
    return dict(total=total, critical=selected)


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, indent=2))
