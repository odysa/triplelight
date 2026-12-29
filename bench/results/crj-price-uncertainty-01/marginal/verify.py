"""Finite cut, rational threshold, minimax and mutation checks."""
from collections import Counter
from fractions import Fraction as Q
from itertools import combinations, combinations_with_replacement, product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prefix_pricing import Instance, expected, marginals, mincut, network, optimum, optima
from toy import check as toy_check, cursor, instance


def stairs(pattern):
    choices = ((), ((0,0),), ((0,1),), ((1,0),), ((1,1),), ((0,1),(1,0)))
    clauses = [(a, i, b, j) for (a, b), p in zip(product(range(2), repeat=2), pattern)
               for i, j in choices[p]]
    return Instance(((0,2),(1,2)), ((2,0),(2,1)), clauses)


def triplets(mask):
    clauses = [(a, 0, b, 0) for a, b in product(range(3), repeat=2) if mask >> (3*a+b) & 1]
    return Instance(((0,), (0,), (0,)), ((0,), (0,), (1,)), clauses)


def hinge(col, k, s):
    return k*s + sum(max(0, q-s) for q in col)


def check_x(game, x, check_linear=True):
    assert game.feasible_x(x)
    lottery = game.lottery(x)
    assert 1 <= len(lottery) <= game.n + 1
    assert sum(q for q, _ in lottery) == 1
    left = Q(0)
    for q, chosen in lottery:
        assert q > 0 and game.feasible(chosen)
        assert game.draw(x, left) == chosen == game.draw(x, left + q/2)
        left += q
    assert marginals(game.n, lottery) == x
    costs = game.top(x)
    assert costs == expected(game, lottery)
    if check_linear:
        linear = [Q(0)] * game.r
        for ids in game.cells.values():
            col = tuple(x[i] for i in ids)
            for k in range(1, game.r+1):
                linear[k-1] += min(hinge(col, k, s) for s in (Q(0), *col))
        assert tuple(linear) == costs
    return costs


def endpoint_game(game, points, best):
    """Solve a two-column matrix game twice. Certify the lower bound by a cut."""
    u, e = best
    if not u:
        assert e == 0 and game.feasible(frozenset())
        return None
    # Each cost point is represented by an actual feasible integral plan.
    frontier = [z for z in points if not any(y != z and y[0] <= z[0] and y[1] <= z[1] for y in points)]
    ratios = {z: (Q(z[0], u), Q(z[1], e)) for z in frontier}
    options = [(max(ratios[z]), ((Q(1), points[z]),)) for z in frontier]
    dual = {Q(0), Q(1)}
    for a, b in combinations(frontier, 2):
        x, y = ratios[a]
        v, w = ratios[b]
        d = x - y - v + w
        if not d:
            continue
        # Primal: a combination making expected normalized costs equal.
        p = (w-v)/d
        if 0 < p < 1:
            options.append((p*x + (1-p)*v, ((p, points[a]), (1-p, points[b]))))
        # Dual: an adversarial price where the two plan lines coincide.
        z = (w-y)/d
        if 0 < z < 1:
            dual.add(z)
    value, lottery = min(options, key=lambda pair: pair[0])
    lower, z = max((min(t*x + (1-t)*y for x, y in ratios.values()), t) for t in dual)
    assert lower == value
    weights = (z.numerator*e, (z.denominator-z.numerator)*u)
    price, _ = optimum(game, weights)
    assert Q(price, weights[0]*u + weights[1]*e) == value
    x = marginals(game.n, lottery)
    after = check_x(game, x, check_linear=False)
    assert max(Q(cost, opt) for cost, opt in zip(after, best)) == value
    return value


def chains(h, length):
    """Two sources with a shared h-edge chain and two isolated targets."""
    edges = [(f"s{i}", "x0") for i in range(2)]
    edges.extend((f"x{j}", f"x{j+1}") for j in range(h))
    edges.extend((f"v{i}_{j+1}", f"v{i}_{j}") for i in range(2) for j in range(length))
    backwards = [(y,x) for x,y in edges]
    left = [cursor(f"s{i}", edges) for i in range(2)]
    right = [cursor(f"v{i}_0", backwards) for i in range(2)]
    assert all(a[1].isdisjoint(b[1]) for a,b in product(left,right))
    clauses = [(a, len(left[a][0])-1, b, len(right[b][0])-1) for a,b in product(range(2),repeat=2)]
    return Instance([trace for trace,_ in left], [trace for trace,_ in right], clauses)


def concave():
    game, _ = instance()
    best = optima(game)
    p = Q(26,33)
    x = (p,)*game.split + (1-p,)*(game.n-game.split)
    upper = game.top(x)
    f = game.costs(frozenset(range(game.split)))
    b = game.costs(frozenset(range(game.split,game.n)))
    stats = Counter()
    worst = Q(0)
    for steps in combinations_with_replacement(range(4,-1,-1), 4):
        if not steps[0]:
            continue
        weights = tuple(a-b for a,b in zip(steps, (*steps[1:], 0)))
        for m in range(5):
            assert sum(steps[:m]) == sum(w*min(k,m) for k,w in enumerate(weights, start=1))
        def price(cap_vector):
            return sum(w*y for w,y in zip(weights,cap_vector))
        joint, _ = optimum(game, weights)
        assert joint == min(price(f), price(b))
        assert price(best) <= joint
        stats["strict_separate_lower_bounds"] += int(price(best) < joint)
        ratio = price(upper)/joint
        assert ratio <= Q(35,33)
        worst = max(worst,ratio)
        stats["positive_prices"] += 1
    assert worst == Q(35,33) and stats["strict_separate_lower_bounds"]
    return dict(stats, worst=str(worst))


def finite():
    stats = Counter()
    values = Counter()
    for r, games in ((2, (stairs(p) for p in product(range(6), repeat=4))),
                     (3, (triplets(m) for m in range(1 << 9))),
                     (2, (chains(h,l) for h,l in product(range(1,6), repeat=2)))):
        for game in games:
            stats[f"instances_r{r}"] += 1
            points = {}
            for plan in game.plans():
                costs = game.costs(plan)
                points.setdefault(costs, plan)
                stats["feasible_prefix_vectors"] += 1
            best = optima(game)
            stats["single_cap_cuts"] += game.r
            assert best == tuple(map(min, zip(*points)))
            weights = (2, 1) if game.r == 2 else (1, 3, 2)
            measured, _ = optimum(game, weights)
            assert measured == min(sum(w*z for w,z in zip(weights,costs)) for costs in points)
            stats["weighted_cut_checks"] += 1
            if r == 2:
                value = endpoint_game(game, points, best)
                if value is not None:
                    stats["endpoint_primal_dual_certificates"] += 1
                    values[str(value)] += 1
    assert values["63/59"] >= 1
    return {"counts": dict(stats), "two_cap_value_histogram": dict(values)}


def rational():
    rows = []
    for game, denominator in ((stairs((5, 2, 1, 4)), 2), (triplets(0b100010001), 3)):
        grid = [Q(i, denominator) for i in range(denominator+1)]
        choices = [tuple(combinations_with_replacement(grid[::-1], len(ids))) for ids in game.cursors]
        stats = Counter()
        for assignment in product(*choices):
            x = sum(assignment, ())
            stats["prefix_monotone_vectors"] += 1
            if not game.feasible_x(x):
                continue
            check_x(game, x)
            stats["feasible_vectors"] += 1
            stats["cap_equalities"] += game.r
        plans = tuple(game.plans())
        for a,b in combinations(plans, 2):
            lottery = ((Q(1,3), a), (Q(2,3), b))
            x = marginals(game.n, lottery)
            new = check_x(game, x, check_linear=False)
            old = expected(game, lottery)
            assert all(x <= y for x,y in zip(new,old))
            stats["plan_pairs"] += 1
            stats["strict_improvements"] += int(new != old)
        rows.append(dict(stats, denominator=denominator))
    assert sum(row["strict_improvements"] for row in rows) > 0
    return rows


def mutations():
    killed = {}
    game = Instance((("a", "b"),), (("c", "d", "e"),), [(0,1,0,2)])
    assert optima(game) == (2,)
    src, dst, arcs = network(game, (1,))
    for tag in ("prefix-F", "prefix-R", "clause", "cap-F", "cap-R", "use-F", "use-R"):
        mutant = [(v,u,w,t) if t == tag else (u,v,w,t) for u,v,w,t in arcs]
        wrong = mincut(src, dst, mutant)[0]
        assert wrong != 2
        killed["reverse_" + tag] = wrong
    weak = [(u,v,1 if tag == "clause" else w,tag) for u,v,w,tag in arcs]
    assert mincut(src, dst, weak)[0] == 1
    killed["weak_implication"] = 1

    # One repeated cell within a role must share a single auxiliary.
    joins = [(0,0,0,1), (1,0,0,1)]
    shared = Instance(((0,), (0,)), ((0,1),), joins)
    split = Instance(((0,), (1,)), ((0,1),), joins)
    assert optima(shared) == (1, 2) and optima(split) == (2, 2)
    killed["per_cursor_auxiliary"] = 2

    # Both coordinates are exactly at the breakpoint. The reverse event
    # alone must be selected in the finite left-endpoint construction.
    tie = Instance(((0,),), ((0,),), [(0,0,0,0)])
    half = Q(1,2)
    x = (half, half)
    assert tie.draw(x, half) == frozenset([1])
    strict_reverse = frozenset(i for i,q in enumerate(x) if (half < q if i == 0 else half > 1-q))
    assert not tie.feasible(strict_reverse)
    killed["strict_reverse_at_tie"] = "uncovered"
    wrong_draw = ((half, frozenset([0])), (half, frozenset([0,1])))
    assert marginals(2, wrong_draw) != x
    killed["inclusive_forward_at_left_endpoint"] = "wrong marginal"
    assert check_x(tie, x) == (1,)
    assert max(x) < 1
    killed["pool_opposite_roles"] = "predicts 1/2 instead of 1"

    # The same cell occurs once on each of two forward cursors.
    free = Instance(((0,), (0,)), (), [])
    assert check_x(free, x) == (half, 1)
    assert min(1, sum(x)) == 1
    killed["cap_of_mean_load"] = "predicts 1 instead of 1/2"
    independent = tuple((Q(1,4), frozenset(i for i in range(2) if bits >> i & 1)) for bits in range(4))
    assert marginals(2, independent) == x
    assert expected(free, independent)[0] == Q(3,4)
    killed["independent_thresholds"] = "cost 3/4 instead of 1/2"

    # A separate hinge threshold is needed for every cell, even for k=1.
    columns = ((Q(1), Q(1)), (Q(0), Q(0)))
    wrong = min(sum(hinge(col, 1, t) for col in columns) for t in (0,1))
    assert wrong == 2 and sum(max(col) for col in columns) == 1
    killed["one_hinge_for_all_cells"] = 2
    # A common price can have an optimum strictly above the weighted
    # sum of the separate minima. The latter only gives a lower bound.
    game, _ = instance()
    assert optimum(game, (0,4,0,1))[0] == 140 > 4*optima(game)[1] + optima(game)[3] == 132
    killed["add_separate_optima_as_equality"] = "132 instead of 140"
    return killed


def check():
    assert toy_check()["all_caps_value"] == "35/33"
    return {"finite": finite(), "rational": rational(), "concave_on_toy": concave(),
            "mutants_rejected": mutations()}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run with assertions enabled")
    print(json.dumps(check(), sort_keys=True, indent=2))
