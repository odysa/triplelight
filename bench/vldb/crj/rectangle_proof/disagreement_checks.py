"""Independent owner masks, exact dynamic orientations and all short exposure words."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations, product, takewhile
import json
from random import Random

from .center_cases import matrix
from .disagreement_cost import Pair, oracle
from .disagreement_join import factory, solve
from .disagreement_panel import MODES, consistent, run
from .disagreement_shapes import crossed, expected, prices, wire, wire_prices
from .expanding_checks import _Observer
from .front_checks import _timeline
from .partition_checks import audit, work
from .partition_cost import expected as switch_expectation, factor, optimum
from .partition_join import guard, scan, solve as partition
from .walks import Snapshot


def observation(plan, word, orders):
    stats = Counter()
    index = factory(plan)(stats)
    index.append(0, 1)
    index.append(1, 0)
    index.append(None, None)
    for strip in word:
        index.start()
        total = 3
        for v in orders[strip]:
            total -= index.size(v)
            if total != 1 or index.complement(index.seen, total) != [2]:
                raise ArithmeticError("duplicate or missing owner")
        index.finish()
    return stats


def binary():
    controls = Counter()
    orders = ((), (0,), (1,), (0, 1), (1, 0))
    for k in range(7):
        for word in product(range(len(orders)), repeat=k):
            ref = Pair(0, 1)
            for j in word:
                ref.expose({v: i for i, v in enumerate(orders[j])})
            versions = {k: observation(k, word, orders) for k in MODES}
            low, high = versions["low"], versions["high"]
            optimum = min(ref.dp)
            fair = low["cross_scans"]+high["cross_scans"]
            defer = versions["defer"]["cross_scans"]
            if (low["binary_opt"] != optimum or high["binary_opt"] != optimum
                    or versions["mirror"]["binary_opt"] != optimum
                    or versions["mirror"]["cross_scans"]+versions["toggle"]["cross_scans"] != fair
                    or fair > 3*optimum or defer != ref.scans or defer > 2*optimum
                    or any(t["duplicate_hits"] != 2*ref.report()["both"] for t in versions.values())):
                raise ArithmeticError(("binary lower bound", word))
            controls.update(cases=1, positive=optimum > 0,
                            deterministic=defer == 2*optimum and optimum > 0,
                            randomized=fair == 3*optimum and optimum > 0)
    return controls


def bundles():
    """Insertion, relabeling and grouped skips under every exposure order on four owners."""
    available = tuple(combinations(range(4), 2))
    controls = Counter()
    rng = Random(86791)
    for bits in range(1 << len(available)):
        edges = [e for i, e in enumerate(available) if bits & (1 << i)]
        rng.shuffle(edges)
        for mode in (*MODES, "one"):
            charged = Counter()
            index = (factory("fixed", 1) if mode == "one" else factory(mode))(charged)
            for v in (None, 0, 1, 2, 3):
                index.append(v, v)
            for a, b in edges:
                index.append(a, b)
                index.append(b, a)
            for order in permutations(range(4)):
                index.start()
                seen, remaining = set(), len(index.keys)
                for v in order:
                    remaining -= index.size(v)
                    seen.add(v)
                    pending = [j for j, (x, y) in enumerate(index.keys)
                               if x not in seen and y not in seen]
                    if (remaining != len(pending)
                            or index.complement(seen, remaining) != pending[::-1]):
                        raise ArithmeticError(("bad incidence", edges, mode, order, v))
                    controls["prices"] += 1
                index.finish()
                if mode == "one" and charged["degree"] > 1:
                    raise ArithmeticError("uncapped outdegree")
                controls["strips"] += 1
            controls.update(cases=1, omissions=charged["omissions"])
    return controls


def audit_offers(joint, separate):
    if len(joint) != len(separate):
        raise ArithmeticError("missing offer stream")
    for (new, *rest), (old, *prior) in zip(joint, separate):
        if rest != prior or len(new) != len(old):
            raise ArithmeticError("changed unswitched scan")
        for (union,), (one, two) in zip(new, old):
            if union > min(one, two):
                raise ArithmeticError("invalid union")


def combine(histories, binary):
    terms = [[price for price, in ledger] for ledger, *_ in histories]
    cut = sum(map(optimum, terms))
    fair = sum(map(switch_expectation, terms))+Fraction(binary["fair_twice"], 2)
    ratio = max([Fraction(3, 2), *(factor(row[0]) for row in terms if row)])
    if fair > ratio*(cut+binary["optimum"]):
        raise ArithmeticError("joint expected budget")


def _check(data, counters, *, fraction, width, inverse=False, compressed=True):
    graph, left, right = data
    ref, chronology, _ = _timeline(data, fraction, inverse)
    counters["cuts"] += 1
    options = dict(guard_fraction=fraction, width=width, inverse=inverse, compressed=compressed)
    plain, listed, chosen = [], [], []
    partition(*data, **options, policy=scan, observe=plain)
    solve(*data, **options, policy=scan, observe=listed)
    audit_offers(listed, plain)
    plans = {}
    for mode in MODES:
        observed = _Observer(graph)
        if mode == "defer":
            result, binary_log = oracle(observed, left, right, fraction=fraction, inverse=inverse,
                                        width=width, compressed=compressed, history=chosen)
            work(result, width, min(len(left), len(right)), compressed, guard, 1)
            audit(chosen, listed, "both", guard, counters)
        else:
            result = run(mode, observed, left, right, **options)
        if (observed.log != chronology or result["count"] != ref.scalar
                or not ref.opt <= result["paid"] <= 2*ref.opt):
            raise ArithmeticError("changed result or chronology")
        plans[mode] = result
        counters["executions"] += 1
    compare = consistent(plans)
    combine(listed, compare)
    if compare["optimum"] != binary_log["optimum"]:
        raise ArithmeticError("wrong dynamic optimum")
    counters.update({"arc_"+k: v for k, v in binary_log.items()})
    counters.update(twice_mean=compare["fair_twice"], scans=2)
    return ref, chronology


def graphs():
    tiny, random = Counter(), Counter()
    for mask in range(512):
        for inv in (False, True):
            for width, right in ((0, {1: 3, 2: 4, 3: 1}), (2, {1: 7, 2: 1})):
                a = {1: 4, 2: 3, 3: 5}
                left, target = (right, a) if inv else (a, right)
                _check((matrix(3, mask), left, target), tiny, fraction=(1, 4),
                       width=width, inverse=inv, compressed=not inv)
    rng = Random(77172)
    for _ in range(256):
        n = rng.randrange(4, 16)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), rng.randint(0, n*n))))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _check((graph, bag(), bag()), random, fraction=(2, 3), width=rng.randint(0, 4),
               inverse=bool(rng.randrange(2)), compressed=bool(rng.randrange(2)))
    return dict(tiny=tiny, seed=77172, random=random)


def fixtures():
    cases, binary_cases = Counter(), Counter()
    for n in range(24, 30):
        ref, chronology = _check(crossed(n), cases, fraction=(0, 1), width=0)
        if (ref.scalar != n*n or list(expected(n)) != chronology
                or prices(n) != (len(chronology), ref.opt)):
            raise ArithmeticError("wrong crossing formula")
    for k in range(5):
        for word in map("".join, product("0hdb", repeat=k)):
            ref, chronology = _check(wire(word), binary_cases, fraction=(0, 1), width=0)
            if wire_prices(word) != (len(chronology), ref.opt, ref.scalar):
                raise ArithmeticError(("wrong exposure formula", word))
    return dict(crossed=cases, binary=binary_cases)


def caps():
    graph, a, b = wire("bh0d")
    ref, log, _ = _timeline((graph, a, b), (0, 1), False)
    out = Counter()
    for mode in MODES:
        for k in range(len(log)+1):
            obs = _Observer(graph)
            result = solve(obs, a, b, width=0, guard_fraction=(0, 1), mode=mode, cap=k)
            if obs.log != log[:k//2*2] or result["count"] != (ref.scalar if k == len(log) else None):
                raise ArithmeticError("invalid budget refusal")
            out.update(cases=1, refused=k < len(log))
    return out


def indistinguishable():
    profiles = []
    for word in ("hh", "hd"):
        graph, a, b = wire(word)
        degrees = tuple(sum(1 for _ in takewhile(lambda e: e[0] is not None, graph.stream(d, v)))
                        for d in (0, 1) for v in sorted(graph.nodes))
        _, log, _ = _timeline((graph, a, b), (0, 1), False)
        profiles.append((degrees, log))
    (first, x), (second, y) = profiles
    upto = wire_prices("h")[0]
    if first != second or x[:upto] != y[:upto] or x == y:
        raise ArithmeticError("products distinguishable before the second strip")
    return dict(degrees=len(first), equal_through=upto,
                first_difference=next(i for i, (a, b) in enumerate(zip(x, y)) if a != b))


if __name__ == "__main__":
    print(json.dumps(dict(binary=binary(), bundles=bundles(), graphs=graphs(),
                          fixtures=fixtures(), caps=caps(), blind=indistinguishable()),
                     indent=2, sort_keys=True))
