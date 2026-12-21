"""Check uniqueness of the cheapest target path and exact checkpoint credit."""
from functools import lru_cache
from itertools import combinations_with_replacement, product

from . import checkpoint as plan


def simple(start, safe, goals, edge):
    # Positive header prices eliminate repeated states and any extra
    # move after first hitting the target. Compare all remaining paths.
    for y in safe:
        if y==start or not edge(start,y):
            continue
        if y in goals:
            yield (y,)
        else:
            for path in simple(y,safe-{start},goals,edge):
                yield (y,*path)


@lru_cache(maxsize=1)
def uniqueness():
    matrices = starts = reachable = longer = ties = 0
    for n in range(1,6):
        for cuts in combinations_with_replacement(range(n+1),n):
            matrices += 1
            def edge(x,y):
                return y<=cuts[n-x]
            for labels in product((0,1,2),repeat=n):
                safe = {i for i,flag in enumerate(labels,1) if flag}
                goals = {i for i,flag in enumerate(labels,1) if flag==2}
                if not goals:
                    continue
                for start in safe-goals:
                    starts += 1
                    paths = list(simple(start,safe,goals,edge))
                    if not paths:
                        continue
                    reachable += 1
                    shorter = min(map(len,paths))
                    cheaper = min(map(sum,paths))
                    winners = [p for p in paths if sum(p)==cheaper]
                    if len(winners)!=1 or len(winners[0])!=shorter or shorter>2:
                        raise ValueError("no unique cheapest short path")
                    longer += shorter==2
                    ties += sum(len(p)==shorter for p in paths)>1
    return dict(matrices=matrices, starts=starts, reachable=reachable, two=longer,
                multiple_shortest=ties)


def sharp():
    total, m, a = 64_049,198,415
    net = total - plan.prior.ring(2) - 2*24
    goal = m+2*316
    def gain(y):
        return min(goal,plan.reach(net,y))
    peak = plan.prior.base.peak
    path = plan.prior.base.solve(a,range(m,min(net//72,2*a,goal)+1),
                                 gain,lambda x,y:peak(m,x,y,True)<=total)
    held = plan.maximum(m,a,path)
    peaks = [[peak(k,x,y,True) for x,y in zip((a,*path),path)] for k in (m,held,held+1)]
    increase = sum(peaks[1])-sum(peaks[0])
    if max(peaks[1])>total or max(peaks[2])<=total or increase!=24*len(path)*(held-m):
        raise ValueError("retention or joint charge bound is not tight")
    return dict(path=path, keep=held, extra=increase, peaks=peaks)
