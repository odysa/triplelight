"""Compare terminal-chain schedules to literal orders without release normalization."""
from collections import Counter
from itertools import combinations, product
import json
from random import Random

from .lifetime_chains import Chains, Object, partners


def _need(ok, why):
    if not ok:
        raise ArithmeticError(why)


def _paths(incoming):
    need = [sum(1 << p for p in prev) for prev in incoming]
    prefix = []

    def run(done):
        if len(prefix) == len(need):
            yield tuple(prefix)
            return
        for i, mask in enumerate(need):
            if not (1 << i) & done and not mask & ~done:
                prefix.append(i)
                yield from run(done | (1 << i))
                prefix.pop()

    yield from run(0)


def _ancestors(incoming):
    reach = []
    for i, prev in enumerate(incoming):
        reach.append({i}.union(*(reach[j] for j in prev)))
    return reach


def _partition(reach, terminals):
    """Exhaust minimum covers on tiny fixtures. Production bounds take a given cover."""
    known = sorted(terminals)
    best = [(i,) for i in known]
    arms = []

    def visit(k):
        nonlocal best
        if len(arms) >= len(best):
            return
        if k == len(known):
            best = list(map(tuple, arms))
            return
        vertex = known[k]
        for arm in arms:
            if arm[-1] in reach[vertex]:
                arm.append(vertex)
                visit(k+1)
                arm.pop()
        arms.append([vertex])
        visit(k+1)
        arms.pop()

    visit(0)
    return tuple(best)


def _literal(order, objects):
    when = {e: i for i, e in enumerate(order)}
    add, drop = [0]*len(order), [0]*len(order)
    for t in objects:
        a = min(when[e] for e in t.triggers)
        b = max(when[e] for e in t.owners)
        _need(max(when[e] for e in t.triggers) <= b, "unsafe owner")
        add[a] += t.size
        drop[b] += t.size-t.keep
    live = peak = 0
    for inc, dec in zip(add, drop, strict=True):
        live += inc
        peak = max(peak, live)
        live -= dec
    return peak


def _objects(reach, terminals, random):
    for _ in range(random.randint(1, 9)):
        owners = random.sample(sorted(terminals), random.randint(1, min(3, len(terminals))))
        allowed = set().union(*(reach[v] for v in owners))
        starts = random.sample(sorted(allowed), random.randint(1, min(4, len(allowed))))
        cost = random.randint(1, 5)
        yield Object(cost, random.randint(0, cost), tuple(starts), tuple(owners))


def _online(d, objects, opt, mode, orders, stats):
    assigned, snapshots, order = {}, {}, []
    delta = under = 0

    def fresh(e):
        return {i for i, t in enumerate(objects) if i not in assigned and e in t.triggers}

    def quote(e, side):
        nonlocal under
        _need((e, side) not in snapshots, "repeated quote")
        now = fresh(e)
        snapshots[e, side] = now
        value = sum(objects[i].size for i in now)
        estimate = value if mode == "exact" else 3*(value//3)
        under = max(under, value-estimate)
        stats["quotes"] += 1
        return estimate

    def commit(e, side):
        nonlocal delta
        order.append(e)
        new = fresh(e)
        growth = sum(objects[i].size for i in new)
        delta = max(delta, growth)
        assigned.update((i, side) for i in new)
        drops = [(assigned[i], t.size-t.keep) for i, t in enumerate(objects)
                 if e in t.owners and all(v in order for v in t.owners)]
        return growth, drops

    def audit(e, side, heads, total, amount):
        old = order[:-1]
        advances = [0]*len(heads)
        true = [0]*len(heads)
        new = set()
        for i, arm in assigned.items():
            t = objects[i]
            true[arm] += t.keep if all(o in old for o in t.owners) else t.size
            if not any(v in old for v in t.triggers):
                new.add(i)
                advances[arm] += t.size
        _need(tuple(true) == total and sum(true) == amount, "charge lookup")
        tested = []
        for j, u in enumerate(heads):
            if u < 0:
                continue
            offer = true[j]-advances[j]
            if mode != "blind":
                for i in snapshots[u, j]:
                    if i in assigned and i not in new:
                        _need(assigned[i] != j, "same-account stale quote")
                        stats["overlaps"] += 1
                    offer += objects[i].size
            tested.append(offer)
        _need(min(tested) <= opt and min(total) <= opt, "witness account")
        slack = delta if mode == "blind" else under
        _need(max(total) <= opt+slack, "account cap")

    cost = d.online(commit, None if mode == "blind" else quote, audit=audit)
    slack = delta if mode == "blind" else under
    k = len(d.parts)
    _need(tuple(order) in orders and _literal(order, objects) == cost, "legal online")
    _need(opt <= cost <= k*opt+(k-1)*slack, "online guarantee")
    stats[mode] += 1
    stats["events"] += len(order)


def _compare(incoming, terminals, random, stats):
    reach = _ancestors(incoming)
    parts = _partition(reach, terminals)
    d = Chains(incoming, parts)
    orders = set(_paths(incoming))
    stats["templates"] += 1
    stats["width_"+str(len(parts))] += 1
    for _ in range(3):
        objects = list(_objects(reach, terminals, random))
        opt = min(_literal(path, objects) for path in orders)
        stats["profiles"] += 1
        stats["orders"] += len(orders)
        for mode in ("blind", "exact", "rounded"):
            _online(d, objects, opt, mode, orders, stats)
        both = parts
        if len(parts) == 1 and len(parts[0]) > 1:
            both = (parts[0][:-1], parts[0][-1:])
        if len(both) == 2:
            cut = Chains(incoming, both)
            oracle = cut.two(objects)
            _need(oracle.exact() == opt and oracle.word(opt-1) is None, "Monge value")
            order = tuple(cut.expand(oracle.word(opt)))
            _need(order in orders and _literal(order, objects) == opt, "Monge path")
            stats["expanded"] += 1


def _cases():
    random = Random(5341)
    sparse = Counter()
    cells = tuple(product(range(3), repeat=2))
    for count in range(1, 10):
        for selected in combinations(cells, count):
            incoming, ends = partners(selected)
            _compare(incoming, set(ends.values()), random, sparse)
    dags = Counter()
    for n in range(1, 5):
        edges = tuple(combinations(range(n), 2))
        for mask in range(1 << len(edges)):
            incoming = [[] for _ in range(n)]
            for j, (a, b) in enumerate(edges):
                if mask >> j & 1:
                    incoming[b].append(a)
            extra = sorted(set().union(*incoming))
            sinks = set(range(n))-set(extra)
            for count in range(len(extra)+1):
                for rem in combinations(extra, count):
                    _compare(incoming, sinks.union(rem), random, dags)
    return dict(sparse=sparse, arbitrary=dags)
