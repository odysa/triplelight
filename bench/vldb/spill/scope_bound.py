"""Offline and minimax memory schedules for a right-deep projection chain.

Leaf operators come first in all vectors, then joins from the root down.
Orientation bits are also in root order, with 1 for left first. They
only control *when* each operand materializes, never its join position.
"""
from fractions import Fraction
from functools import lru_cache
from itertools import product
import json


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def layout(leaves, out):
    n = len(leaves)
    require(n >= 2 and len(out) == n and out[-1] == leaves[-1], "not a binary chain")
    require(all(type(x) is int and x >= 0 for x in (*leaves, *out)), "invalid size")
    require(all(out[i] <= min(leaves[i], out[i+1]) for i in range(n-1)), "expanding output")
    return (*leaves, *(leaves[i]+out[i+1] for i in range(n-1)))


def offsets(leaves, out, word):
    held, at_leaf, at_join = 0, [], []
    for i, left_first in enumerate(word):
        at_join.append(held)
        at_leaf.append(held + (0 if left_first else out[i+1]))
        if left_first:
            held += leaves[i]
    return (*at_leaf, held, *at_join)


def peak(costs, suspended):
    return max(a+b for a, b in zip(costs, suspended, strict=True))


def oracle(leaves, out, costs):
    """Known local peaks. Both orders keep the same join arguments."""
    n = len(leaves)
    result = costs[n-1]
    for i in reversed(range(n-1)):
        left = max(costs[i], leaves[i] + result)
        right = max(result, out[i+1] + costs[i])
        result = max(costs[n+i], min(left, right))
    return result


@lru_cache(maxsize=None)
def schedules(n):
    """All legal serial traversals, including interleaved subtrees.
    Each invocation records the completed outputs outside its inputs.
    """
    deps = [frozenset() for _ in range(n)]
    deps += [frozenset((i, n+i+1 if i+2 < n else i+1)) for i in range(n-1)]
    trace = [None] * len(deps)
    order = []
    result = []

    def visit(todo, live):
        if not todo:
            # Leaf i leads exactly when its sibling has not yet started.
            positions = tuple(order.index(i) for i in range(n))
            bits = tuple(int(p < min(positions[i+1:])) for i, p in enumerate(positions[:-1]))
            result.append((bits, tuple(trace)))
            return
        for node in todo:
            if deps[node] <= live:
                order.append(node)
                trace[node] = tuple(live-deps[node])
                visit(todo-{node}, (live-deps[node]) | {node})
                order.pop()

    visit(set(range(len(trace))), set())
    return result


def expanded(leaves, out):
    outputs = (*leaves, *out[:-1])
    for word, trace in schedules(len(leaves)):
        yield word, tuple(sum(outputs[t] for t in live) for live in trace)


def excess(s, t):
    return max(a-b for a, b in zip(s, t, strict=True))


def extremal(floor, trace):
    """Make every invocation tight at this adversary's minimum peak."""
    limit = peak(floor, trace)
    return tuple(limit-v for v in trace)


def check(leaves, out):
    n = len(leaves)
    floor = layout(leaves, out)
    test_law(leaves, out)
    words = list(product((0, 1), repeat=n-1))
    traces = {w: offsets(leaves, out, w) for w in words}
    general = set()
    for w, actual in expanded(leaves, out):
        require(all(a <= b for a, b in zip(traces[w], actual, strict=True)), "serialization costs more")
        general.add(actual)
    counted = (0,)*(n-2)+(int(leaves[-2] <= leaves[-1]),)
    held = min(leaves[-2:])
    b = max(floor)
    lower = max(floor[n:])
    require(max(traces[counted]) == held and min(map(max, traces.values())) == held,
            "missed minimum dormant footprint")
    for w, trace in traces.items():
        inputs = peak(floor[n:], trace[n:])
        require(inputs <= (n-1)*lower, "left-input bound")
        if w == counted:
            require(inputs == lower, "redundant input residency")
    if not b:
        return len(general), 0, 0

    columns = [(t, peak(floor, t), extremal(floor, t)) for t in traces.values()]
    scores = []
    for w, trace in traces.items():
        largest = Fraction(0)
        for t, limit, profile in columns:
            require(oracle(leaves, out, profile) == limit, "adversarial profile has wrong optimum")
            difference = excess(trace, t)
            require(peak(profile, trace) == limit+difference, "inexact payoff")
            largest = max(largest, Fraction(difference, limit))
        scores.append(largest)
        if w == counted:
            require(largest == Fraction(held, b), "counted minimax regret")
    require(min(scores) == Fraction(held, b), "deterministic lower bound failed")
    checks = 0
    for slack in product((0, 1), repeat=len(floor)):
        costs = tuple(x+e for x, e in zip(floor, slack, strict=True))
        best = min(peak(costs, t) for t in general)
        require(oracle(leaves, out, costs) == best, "interleaving improved peak")
        require(peak(costs, traces[counted])*b <= (b+held)*best, "instance ratio")
        checks += 1
    return len(general), len(words)**2, checks


def families(n):
    def suffix(leaves, tail):
        if len(tail) == len(leaves):
            yield tail
            return
        limit = min(leaves[-len(tail)-1], tail[0])
        for x in range(limit+1):
            yield from suffix(leaves, (x, *tail))
    for leaves in product(range(3), repeat=n):
        for out in suffix(leaves, leaves[-1:]):
            yield leaves, out


def mixed(n):
    """Unit-size leaves and unit nonempty intersections at all depths."""
    require(n >= 2, "too short")
    m = n-2
    denominator = 3**(m+1)-1
    winning = Fraction(1, 3) - Fraction(1, 6*denominator)
    sizes = (1,)*n
    floor = layout(sizes, sizes)
    traces = {w: offsets(sizes, sizes, w) for w in product((0, 1), repeat=n-1)}
    normalizers = {w: peak(floor, t) for w, t in traces.items()}

    def law(masses):
        probabilities = {}
        for j, p in enumerate((1-sum(masses), *masses)):
            upper = tuple(int(i == j) for i in range(1, m+1))
            for bottom in (0, 1):
                probabilities[upper+(bottom,)] = Fraction(p, 2)
        require(min(probabilities.values()) >= 0 and sum(probabilities.values()) == 1, "bad distribution")
        return probabilities

    learner = law([Fraction(3**(j-1), denominator) for j in range(1, m+1)])
    adversary = law([Fraction(2*3**(m-j+1), denominator) for j in range(1, m+1)])

    def payoff(s, t):
        return Fraction(excess(traces[s], traces[t]), normalizers[t])

    upper = max(sum(p*payoff(s, t) for s, p in learner.items()) for t in traces)
    lower = min(sum(p*payoff(s, t) for t, p in adversary.items()) for s in traces)
    require(upper == lower == winning, "mixed saddle point failed")
    return dict(leaves=n, actions=len(traces), support=len(learner), ratio=str(1+winning))



def one_switch(leaves):
    """Upper bound using leaf sizes only, without intersection statistics."""
    n = len(leaves)
    small, large = sorted(leaves[-2:])
    total = small + large
    start_small = int(leaves[-2] <= leaves[-1])
    if 5*small <= 2*total:
        return {(0,)*(n-2)+(start_small,): Fraction(1)}
    m, big = Fraction(small, total), Fraction(large, total)
    upper = [Fraction(l, total) for l in leaves[:-2]]

    def last_under(bound, end):
        return next((j for j in range(end-1, -1, -1) if upper[j] < bound), None)

    j = last_under(Fraction(17, 50), n-2)
    q, p = Fraction(1, 2), Fraction(0)
    if j is not None:
        a = upper[j]
        q = (big-a)/(1-2*a)
        if 4*a < 1:
            p = (Fraction(1, 10)-Fraction(2, 5)*a)/(Fraction(1, 4)-a/2)
        if 10*a > 3:
            j = last_under(Fraction(2, 25), j)
            if j is not None:
                p = Fraction(1, 4)
    weights = {}
    for first, mass in ((start_small, q), (1-start_small, 1-q)):
        for switch, prob in ((None, 1-p), (j, p)):
            if mass*prob:
                w = tuple(int(i == switch) for i in range(n-2)) + (first,)
                weights[w] = mass*prob
    require(min(weights.values()) >= 0 and sum(weights.values()) == 1, "bad threshold law")
    return weights


def test_law(leaves, out):
    floor = layout(leaves, out)
    learner = [(offsets(leaves, out, word), p) for word, p in one_switch(leaves).items()]
    size = 0
    for word in product((0, 1), repeat=len(leaves)-1):
        t = offsets(leaves, out, word)
        limit = peak(floor, t)
        loss = sum(p*excess(s, t) for s, p in learner)
        require(5*loss <= 2*limit, "threshold law exceeded its bound")
        size += len(learner)
    return size


def irregular():
    # Bits 100, 010 and 001 refer to the first, second and third
    # upper joins. Each distribution also flips a fair bottom coin.
    leaves = (2, 5, 5, 5, 5)
    floor = layout(leaves, leaves)
    traces = {w: offsets(leaves, leaves, w) for w in product((0, 1), repeat=4)}

    def law(weights):
        require(sum(weights.values()) == 41, "bad witness")
        return {tuple(map(int, key))+(bit,): Fraction(mass, 82)
                for key, mass in weights.items() for bit in (0, 1)}

    learner = law({"000": 31, "100": 10})
    dual = law({"001": 12, "010": 13, "100": 16})

    def loss(s, t):
        return Fraction(excess(traces[s], traces[t]), peak(floor, traces[t]))

    upper = max(sum(p*loss(s, t) for s, p in learner.items()) for t in traces)
    lower = min(sum(p*loss(s, t) for t, p in dual.items()) for s in traces)
    require(upper == lower == Fraction(15, 41), "skew witness failed")
    grid = list(product((0, 7, 8, 12, 24, 25, 30, 31, 33, 34), repeat=2))
    examples = 0
    pairs = 0
    switches = {}
    for a, b in grid:
        for small in (0, 40, 41, 45, 49, 50):
            for big_first in (False, True):
                bottom = (small, 100-small)
                if big_first:
                    bottom = bottom[::-1]
                points = (a, b, 41, *bottom)
                counts = tuple(min(points[j:]) for j in range(len(points)))
                pairs += test_law(points, counts)
                key = len(one_switch(points))
                switches[key] = switches.get(key, 0) + 1
                examples += 1
    return dict(witness=str(1+upper), pairs=pairs, cases=examples, supports=switches)


def failures():
    # B expands against C. Processing the other sibling in the
    # middle can now beat both contiguous subtree choices.
    leaves, out = (1, 1, 2), (0, 2, 2)
    costs = (3, 4, 2, 3, 3)
    all_orders = min(peak(costs, t) for _, t in expanded(leaves, out))
    postorder = oracle(leaves, out, costs)
    require((all_orders, postorder) == (4, 5), "missing expansion boundary")
    # Larger first, no count, single mandatory join, empty answer.
    a = 2**20
    traces = offsets((a, 1), (0, 1), (1,))
    profile = (a, a+1, a+1)
    ratio = Fraction(peak(profile, traces), oracle((a, 1), (0, 1), profile))
    require(ratio == Fraction(2*a+1, a+1), "no-count boundary")
    return dict(expanding=dict(all_orders=all_orders, postorder=postorder), no_count=str(ratio))


def results():
    checks = []
    for n in (2, 3, 4):
        records = [check(leaves, out) for leaves, out in families(n)]
        unique, pairs, profiles = (sum(col) for col in zip(*records))
        checks.append(dict(leaves=n, instances=len(records), topological=len(schedules(n)),
                           traces=unique, adversarial_pairs=pairs, profiles=profiles))
    return dict(finite=checks, uniform=[mixed(n) for n in range(2, 11)], negative=failures(), skew=irregular())


if __name__ == "__main__":
    print(json.dumps(results(), sort_keys=True, indent=2))
