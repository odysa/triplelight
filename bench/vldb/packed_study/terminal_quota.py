"""Select terminal spans under two nested budgets, in order-independent counting passes."""
from array import array
from dataclasses import dataclass

from output_schedule import ENTRY
from pool_model import pages
from stream_certificate import require
from terminal_schedule import batches, natural, schedule, summarize, views

MAX = 6171
HISTOGRAM = 2*(MAX+1)*4


@dataclass(frozen=True)
class Choice:
    amount: int
    stage: int
    direct: int
    known: bool

    def cost(self, take):
        count = self.direct if take else self.stage
        return batches(count), count, 0 if take else self.amount

    def crosses(self):
        return batches(self.direct) > batches(self.stage)


def alternatives(trace, groups):
    for g in groups:
        before = (g.last-g.first)*ENTRY
        known = natural(trace, g.last)
        body = sum(trace.sizes[g.first:g.last])-before
        for chain, prior, last in ((g.body, body, trace.sizes[g.last]-ENTRY),
                                   (g.entries, before, ENTRY)):
            count = views(chain)
            if g.copied:
                require(1 <= last <= MAX, "unsupported suffix size")
                prefix = views(chain[:pages(prior)])
                require(0 <= prefix <= count, "inconsistent extent count")
                yield Choice(last, count, prefix+1, known)
            else:
                require(g.first == g.last, "preselected direct nonsingleton")
                yield Choice(0, count+1, count+1, known)


class Quotas:
    """Admit all no-growth choices, then the largest valid suffixes by histogram."""
    def __init__(self, items, calls, limits):
        bins = [array("I", [0])*(MAX+1) for _ in range(2)]
        require(sum(b.itemsize*len(b) for b in bins) == HISTOGRAM, "invalid counter size")
        calls -= 2
        for item in items:
            take = item.direct <= item.stage
            used, count, _ = item.cost(take)
            calls -= used
            limits -= count
            if not take:
                require(item.direct == item.stage+1 and item.amount > 0, "non-unit charge")
                bins[item.crosses()][item.amount] += 1
        self.room = (limits, calls)
        self.cut = [MAX+1, MAX+1]
        self.count = [0, 0]
        if not self.fits():
            return
        for value in range(MAX, 0, -1):
            if not limits:
                break
            for extra, table in enumerate(bins):
                n = min(table[value], limits)
                if extra:
                    n = min(n, calls)
                if n:
                    self.cut[extra], self.count[extra] = value, n
                    limits -= n
                    calls -= extra*n

    def fits(self):
        return min(self.room) >= 0

    def take(self, item):
        if item.direct <= item.stage:
            return True
        kind = item.crosses()
        if item.amount == self.cut[kind] and self.count[kind]:
            self.count[kind] -= 1
            return True
        return item.amount > self.cut[kind]


def score(items, take, base):
    calls = 2
    vectors = saved = accepted = charged = crossing = 0
    for item in items:
        submit = take(item)
        used, count, _ = item.cost(submit)
        calls += used
        vectors += count
        if submit and item.amount:
            accepted += 1
            saved += item.amount
            charged += int(item.direct > item.stage)
            crossing += int(item.crosses())
    return dict(calls=calls, views=vectors, inserted=base-saved, saved=saved,
                submitted=accepted, additional_views=charged, additional_calls=crossing)


def optimum(trace, plan, base):
    groups, _ = plan
    prices = Quotas(alternatives(trace, groups), base["calls"], base["views"])
    view_room, call_room = prices.room
    result = dict(feasible=prices.fits(), view_room=view_room, call_room=call_room)
    if prices.fits():
        staged = summarize(trace, "baseline", plan)
        result.update(cutoffs=list(prices.cut), ties=list(prices.count))
        result.update(score(alternatives(trace, groups), prices.take, staged["inserted"]))
        require(not any(prices.count) and result["calls"] <= base["calls"]
                and result["views"] <= base["views"], "incorrect quota replay")
    return result


def compare(trace, verify=None):
    fixed = schedule(trace)
    early = schedule(trace, ends={g.last for g in fixed[0]})
    baseline = summarize(trace, "baseline", fixed)
    result = {}
    for label, rule in {
        "baseline": lambda _: False,
        "guard": lambda item: not item.crosses(),
        "natural": lambda item: item.known and item.direct <= item.stage,
        "strict": lambda item: item.direct <= item.stage,
    }.items():
        result[label] = score(alternatives(trace, fixed[0]), rule, baseline["inserted"])
    require(all(result["baseline"][k] == baseline[k] for k in ("calls", "views", "inserted")),
            "changed baseline")
    result["fixed"] = optimum(trace, fixed, baseline)
    result["early"] = optimum(trace, early, baseline)
    require(result["fixed"]["feasible"] and
            result["fixed"]["inserted"] <= result["strict"]["inserted"],
            "weaker than the individual decision")
    feasible = [k for k in ("fixed", "early") if result[k]["feasible"]]
    winner = min(feasible, key=lambda k: tuple(result[k][x] for x in ("inserted", "calls", "views")))
    result["both"] = dict(result[winner], layout=winner)
    if verify:
        verify(trace, fixed, early, result)
    return result
