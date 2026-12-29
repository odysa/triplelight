"""A public, constructed instance separating endpoint charges and all caps."""
from collections import defaultdict, deque
from fractions import Fraction as Q
from itertools import product
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prefix_pricing import Instance, expected, marginals, optimum, optima


def cursor(root, edges):
    neighbors = defaultdict(list)
    for x, y in edges:
        neighbors[x].append(y)
    queue, seen, events = deque([root]), {root}, []
    while queue:
        x = queue.popleft()
        previous = None
        for y in sorted(neighbors[x]):
            events.append((x, previous))
            previous = y
            if y not in seen:
                seen.add(y)
                queue.append(y)
        events.append((x, previous))  # List end, including at an empty vertex.
    return tuple(events), seen


def instance():
    # Four sources share a two-edge suffix in pairs.
    edges = [(f"s{i}", f"u{i//2}") for i in range(4)]
    for i in range(2):
        edges.extend([(f"u{i}", f"v{i}"), (f"v{i}", f"w{i}")])
    # Each reverse cursor follows two private edges to h and then
    # traverses the same two-edge suffix in the reversed graph.
    edges.extend([("a", "b"), ("b", "h")])
    for i in range(4):
        edges.extend([("h", f"p{i}"), (f"p{i}", f"t{i}")])
    backwards = [(y, x) for x, y in edges]
    left = [cursor(f"s{i}", edges) for i in range(4)]
    right = [cursor(f"t{i}", backwards) for i in range(4)]
    assert all(not (a[1] & b[1]) for a, b in product(left, right))
    forward, reverse = ([trace for trace, _ in arm] for arm in (left, right))
    assert list(map(len, forward)) == [7] * 4
    assert list(map(len, reverse)) == [9] * 4
    # Disjoint reached sets rule out both arrival and meeting. A negative
    # demand is certified by exhaustion of either of its two cursors.
    clauses = [(i, len(f)-1, j, len(b)-1) for i, f in enumerate(forward)
               for j, b in enumerate(reverse)]
    return Instance(forward, reverse, clauses), edges


def check():
    game, edges = instance()
    f, b = frozenset(range(game.split)), frozenset(range(game.split, game.n))
    assert game.feasible(f) and game.feasible(b)
    assert game.costs(f) == (18, 28, 28, 28)
    assert game.costs(b) == (21, 26, 31, 36)
    best = optima(game)
    assert best == (18, 26, 28, 28)
    assert game.costs(f)[::3] == best[::3]  # Simultaneous endpoint optimum.
    p = Q(26, 33)
    x = (p,)*game.split + (1-p,)*(game.n-game.split)
    lottery = game.lottery(x)
    assert lottery == ((p, f), (1-p, b))
    assert marginals(game.n, lottery) == x
    assert game.draw(x, p) == b
    assert game.top(x) == expected(game, lottery)
    ratios = tuple(z / opt for z, opt in zip(game.top(x), best))
    # Every distribution pays at least min_plan(4 C_2 + C_4).
    # A ratio T on every cap implies 4 E[C_2] + E[C_4] <= T(4 C*_2 + C*_4).
    weights = (0, 4, 0, 1)
    lower, _ = optimum(game, weights)
    denominator = sum(w*opt for w, opt in zip(weights, best))
    assert (lower, denominator) == (140, 132)
    assert max(ratios) == Q(lower, denominator) == Q(35, 33)
    # The ratio is different against a price chosen after seeing the draw.
    adaptive = sum(q * max(Q(z, opt) for z, opt in zip(game.costs(plan), best))
                   for q, plan in lottery)
    assert adaptive == Q(37, 33)
    return {"graph_edges": sorted(edges), "events": game.n, "clauses": len(game.clauses),
            "forward_costs": game.costs(f), "reverse_costs": game.costs(b), "optima": best,
            "endpoint_value": "1", "forward_probability": str(p), "reverse_probability": str(1-p),
            "expected_costs": list(map(str, game.top(x))), "ratios": list(map(str, ratios)),
            "lower_bound_weights": weights, "weighted_cut": lower, "weighted_optima": denominator,
            "all_caps_value": str(max(ratios)), "post_draw_value_of_this_lottery": str(adaptive)}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run with assertions enabled")
    print(json.dumps(check(), sort_keys=True, indent=2))
