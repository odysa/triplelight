"""Dual price of selecting whole shared groups in each predicate strip."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

import join_model
import page_check


def packing(demand, capacity):
    """Assign each unit of avoidable class cost to a single owner fee.

    Reroute prior assignments on a shortest alternating path. Free fees
    certify a sound lower bound on every feasible projection plan.
    """
    placed = [Counter() for _ in capacity]
    value = 0
    for first, price in demand.items():
        while price:
            queue = [first]
            prev = {first: None}
            allocated = None
            for group in queue:
                for owner in group:
                    if capacity[owner]:
                        allocated = (group,owner)
                        break
                    for prior in placed[owner]:
                        if prior not in prev:
                            queue.append(prior)
                            prev[prior] = (group,owner)
                if allocated:
                    break
            if not allocated:
                break
            group,owner = allocated
            delta = min(price,capacity[owner])
            path = []
            while group != first:
                old = group
                group,via = prev[group]
                delta = min(delta,placed[via][old])
                path.append((via,old,group))
            price -= delta
            value += delta
            capacity[owner] -= delta
            placed[owner][allocated[0]] += delta
            for via,old,new in path:
                placed[via][old] -= delta
                if not placed[via][old]:
                    del placed[via][old]
                placed[via][new] += delta
    return value


def objective(tasks):
    holders = defaultdict(list)
    fees = []
    direct = 0
    for i,(xs,ys) in enumerate(tasks):
        fees.append(1+len(ys))
        direct += len(xs)+fees[-1]
        for x in xs:
            holders[x].append(i)
    all_classes = floor = 0
    demand = {}
    for owners,n in Counter(map(tuple,holders.values())).items():
        cols = set().union(*(tasks[i][1] for i in owners))
        share = 1+n+len(cols)
        separate = n*len(owners)
        all_classes += share
        floor += min(share,separate)
        if share > separate:
            demand[owners] = share-separate
    return direct,all_classes,floor+packing(demand,fees)


def clip(keys,lo,hi):
    return keys[bisect_left(keys,lo):bisect_right(keys,hi)]


def forecast(source,queries,n,cap,mode):
    stars = {(s,a):[] for s,p,_,r in queries for a in (p,r)}
    for s,p,o in join_model.triples(source):
        if (s,p) in stars:
            stars[s,p].append(o)
    by_predicate = defaultdict(list)
    for s,p,q,r in queries:
        xs = [x for x in stars[s,p] if (x,q) not in stars]
        by_predicate[q].append((xs,stars[s,r]))
    totals = Counter(many_stars=0,many_classes=0,many_cut=0)
    works = mixed = 0
    with source.open("rb") as data:
        for leaf in page_check.adaptive(data,n,cap,mode,Counter()):
            rows,ps,targets = zip(*leaf)
            a,b,c,d = min(rows),max(rows),min(targets),max(targets)
            if n<=cap:
                a=c=0
                b=d=(1<<64)-1
            for q in set(ps).intersection(by_predicate):
                tasks = []
                for xs,ys in by_predicate[q]:
                    x = clip(xs,a,b)
                    y = clip(ys,c,d)
                    if x and y:
                        tasks.append((x,y))
                if tasks:
                    direct,shared,cut = objective(tasks)
                    totals.update(many_stars=direct,many_classes=shared,many_cut=cut)
                    works += 1
                    mixed += int(cut<min(direct,shared))
    return dict(prices=totals,groups=works,mixed=mixed)
