"""Check the owner ledger using full snapshots, closure and two independent prices."""
from collections import Counter
from fractions import Fraction
from functools import partial
from itertools import combinations_with_replacement
import json
from random import Random

from .center_cases import matrix
from .expanding_checks import _Observer
from .front_checks import _timeline
from .partition_cost import Quantile, expected, factor, lower, optimum, trigger
from .partition_join import _Aggregate, _Partition, always, empty, guard, scan, solve
from .partition_shapes import decoy, prices, rivals, rivals_prices, expected as sequence
from .run_checks import check as interval
from .run_shapes import padded
from .two_ends import _play
from .walks import Snapshot


class _Check(_Partition):
    """Ignore maintained label indexes when reconstructing the expected groups."""
    def __init__(self, *args):
        super().__init__(*args)
        self.frozen = {rule: ([], []) for rule in self.meet.buckets}

    def corner(self, k):
        if not super().corner(k):
            return False
        for side, axis in enumerate(self.axes):
            if k >= axis.n:
                continue
            counts = Counter(v for t in self.axes[1-side].tapes for v in t.seen)
            eligible = [v for v in axis.tapes[k].seen if counts[v]]
            for rule in self.frozen:
                owner = None
                if eligible:
                    owner = eligible[0] if rule == "first" else max(eligible, key=counts.get)
                self.frozen[rule][side].append(owner)
                if self.frozen[rule][side] != self.meet.buckets[rule][side].keys:
                    raise ArithmeticError("wrong canonical owner")
        return True

    def strip(self, side, k):
        self.prior = -1
        return super().strip(side, k)

    def candidate(self, other, tape):
        for rule, axis in self.frozen.items():
            values = axis[1-self.meet.side]
            remaining = sum(v not in tape.seen for v in values)
            if remaining != self.meet.uncovered[rule]:
                raise ArithmeticError("incorrect complement")
        rank = super().candidate(other, tape)
        if rank <= self.prior:
            raise ArithmeticError("order violation")
        for j in range(self.prior+1, min(rank, other.used)):
            if other.closed[j] is None and tape.seen.keys().isdisjoint(other.tapes[j].seen):
                raise ArithmeticError("unwitnessed skip")
        self.prior = rank
        return rank


def work(trial, width, matched, compressed, policy, copies):
    interval(trial, width, matched, compressed)
    s = Counter(trial)
    if (s["owner_tests"] > s["incidences"] or s["discount_tests"] > copies*s["incidences"]
            or s["buckets"] > s["sorted_ranks"]+s["incidences"]+s["cross_scans"]
            or s["filtered"] > s["sorted_ranks"] or s["strip_calls"] > s["strip_charge"]
            or policy is guard and s["sorted_ranks"] > s["switches"]+s["paid_before"]):
        raise ArithmeticError(("unfunded work", trial))


def audit(history, reference, choice, policy, totals):
    if len(history) != len(reference):
        raise ArithmeticError("lost strips")
    for (observed, calls, actual, switched), (all_prices, _, _, _) in zip(history, reference):
        prices = all_prices if choice == "both" else [(p[int(choice == "support")],) for p in all_prices]
        if observed != prices[:len(observed)]:
            raise ArithmeticError("changed offer prefix")
        posted = list(map(min, prices))
        exact = optimum(posted)
        if any(a < b for a, b in zip(posted, posted[1:])):
            raise ArithmeticError("rising price")
        if policy is guard:
            stop, price = trigger(posted)
            if (actual != price or switched != (stop < len(posted))
                    or actual > max(0, 2*exact-1)):
                raise ArithmeticError("bad deterministic envelope")
            totals.update(strips=1, positive=exact > 0, oracle=exact, chosen=actual,
                          equal=actual == 2*exact-1, visits=calls,
                          regressions=calls > len(posted))
        if actual < exact or actual < calls:
            raise ArithmeticError("incorrect stopping model")


def _execute(data, fraction, counters):
    graph, a, b = data
    for inv in (False, True):
        left, right = (b, a) if inv else (a, b)
        ref, log, _ = _timeline((graph, left, right), fraction, inv)
        counters["timelines"] += 1
        for width, compressed in ((0, True), (1, False), (2, True)):
            controls = (("both", scan), ("first", guard), ("support", guard), ("both", guard),
                        ("both", empty), ("both", always), ("both", Quantile(Fraction(1, 2))))
            for choice, policy in controls:
                seen, history = _Observer(graph), []
                registry = partial(_Aggregate, compressed=compressed, jump=True, choice=choice,
                                   observe=history, policy=policy)
                trial = _play(seen, left, right, fraction, width, "packed", False, inv,
                              None, _Check, registry)
                work(trial, width, min(len(a), len(b)), compressed, policy, 1+(choice == "both"))
                if trial["count"] != ref.scalar or seen.log != log or not ref.opt <= trial["paid"] <= 2*ref.opt:
                    raise ArithmeticError("incorrect execution")
                if policy is scan:
                    reference = history
                audit(history, reference, choice, policy, counters)
                counters["runs"] += 1


def graphs():
    tiny, random = Counter(), Counter()
    for mask in range(512):
        for right in ({1: 1, 2: 5, 3: 2}, {1: 4, 3: 1}):
            _execute((matrix(3, mask), {1: 7, 2: 2, 3: 1}, right), (1, 4), tiny)
    rng = Random(101930)
    for _ in range(192):
        n = rng.randrange(4, 15)
        count = rng.randrange(min(n*n, 4*n)+1)
        graph = Snapshot(range(n), (divmod(e, n) for e in rng.sample(range(n*n), count)))

        def bag():
            return {v: rng.randint(1, 7) for v in sorted(rng.sample(range(n), rng.randint(1, n)))}

        _execute((graph, bag(), bag()), (2, 3), random)
    return dict(tiny=tiny, seed=101930, random=random)


def monotone():
    results = Counter()
    for n in range(1, 9):
        for values in combinations_with_replacement(range(9), n):
            prices = values[::-1]
            opt = optimum(prices)
            charged = trigger(prices)[1]
            lottery = expected(prices)
            limit = factor(prices[0])*opt
            if not opt <= charged <= max(0, 2*opt-1) or not opt <= lottery <= limit:
                raise ArithmeticError(("competitive stopping", prices))
            results.update(runs=1, positive=opt > 0, tight=charged == 2*opt-1,
                           exact_random=lottery == limit and opt > 0)
    return dict(checks=results, lower=[lower(m) for m in (*range(1, 17), 32, 64)])


def scheduled():
    totals = Counter()
    for k in range(3, 8):
        for n in range(max(12, 3*k), max(12, 3*k)+4):
            plans = [(decoy(n, k), prices(n, k)["optimum"], k-1)]
            plans.extend((rivals(n, k, first=f), rivals_prices(n, k, f)[1], 0) for f in (True, False))
            for data, claimed, width in plans:
                ref, log, _ = _timeline(data, (0, 1), False)
                if ref.opt != claimed or ref.scalar != n*n:
                    raise ArithmeticError("incorrect event optimum")
                totals["cuts"] += 1
                graph, left, right = data
                for choice in ("first", "support", "both"):
                    for policy in (scan, guard):
                        watcher = _Observer(graph)
                        trial = solve(watcher, left, right, width=width, choice=choice,
                                      policy=policy, guard_fraction=(0, 1))
                        if watcher.log != log or trial["count"] != n*n:
                            raise ArithmeticError("changed padded family")
                        totals["runs"] += 1
    return totals


def failures():
    # The initial graph put outgoing padding on the wrong hub. Compare the
    # predicted sequence to its actual paid events even when total prices tie.
    graph, a, b = decoy(9, 3, misplaced=True)
    observe = _Observer(graph)
    result = solve(observe, a, b, policy=scan, choice="first", guard_fraction=(0, 1))
    target = list(sequence(9, 3))
    diffs = [(i, x, y) for i, (x, y) in enumerate(zip(target, observe.log)) if x != y]
    if not diffs or result["count"] != 81 or len(target) != len(observe.log):
        raise ArithmeticError("lost chronology control")
    old_bound = prices(12, 4)["guard"]-1
    actual = solve(*decoy(12, 4), choice="first", width=3, guard_fraction=(0, 1))["calls"]
    if old_bound >= actual:
        raise ArithmeticError("missing k=4 residual pivot")
    return dict(misplaced=dict(first=diffs[0], differences=len(diffs), charged=len(target)),
                fourth_group=dict(rejected_prediction=old_bound, actual=actual))


def limits():
    graph, a, b = padded(12, 3, striped=True)
    ref, log, _ = _timeline((graph, a, b), (1, 4), False)
    totals = Counter()
    for suffix in (False, True):
        for compressed in (False, True):
            for cap in range(len(log)+1):
                watch = _Observer(graph)
                trial = solve(watch, a, b, suffix=suffix, cap=cap, compressed=compressed)
                if (watch.log != log[:cap//2*2]
                        or trial["count"] != (ref.scalar if cap == len(log) else None)):
                    raise ArithmeticError("invalid partial result")
                totals.update(runs=1, refused=trial["count"] is None)
    return totals


if __name__ == "__main__":
    print(json.dumps(dict(graphs=graphs(), prices=monotone(), fixtures=scheduled(),
                          failed=failures(), limits=limits()), indent=2, sort_keys=True))
