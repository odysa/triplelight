"""Post-registration theorem check with a sum-of-header-bytes shortest path."""
from functools import lru_cache
from heapq import heappop, heappush
from itertools import combinations_with_replacement

from .contraction import TOTAL, reach

HEADER = ("goal", "steps", "destination", "reachable", "header_bytes")
FIRST, OLD, NET = 399, 514, 54_601
GOALS = (399, 648, 651, 699)


@lru_cache(maxsize=1)
def minimum():
    # Classify every outgoing edge independently of the prefix solver.
    # Keep exactly those states where an immediate fallback protects
    # the unchanged result, even if the eventual target is higher.
    nodes = [v for v in range(FIRST, 2*OLD+1) if reach(NET,v) >= reach(NET,OLD)]
    paid = {}
    queue = [(0, 0, OLD)]
    while queue:
        cost, steps, x = heappop(queue)
        if x in paid:
            continue
        paid[x] = cost, steps
        for y in nodes:
            if y in paid:
                continue
            overlap = (x+y)*48+24*FIRST
            if max(72*x,72*y,overlap) <= TOTAL:
                heappush(queue,(cost+48*y,steps+1,y))
    result = []
    for demand in GOALS:
        charge, length, end = min((cost, depth, x) for x,(cost,depth) in paid.items()
                                  if reach(NET,x) >= demand)
        result.append((demand, length, end, reach(NET,end), charge))
    # The step-function price lower bound applies to every endpoint.
    costs = [r[-1] for r in result]
    delta = [b-a for a,b in zip(costs,costs[1:])]
    for x,(cost,_) in paid.items():
        floor = sum(d for d,goal in zip(delta,GOALS[1:]) if reach(NET,x) >= goal)
        if floor > cost:
            raise ValueError("endpoint violated price floor")
    return tuple(result)


def mix():
    rows = minimum()
    costs = [r[-1] for r in rows]
    delta = [b-a for a,b in zip(costs,costs[1:])]
    checks = 0
    for low, middle, high in combinations_with_replacement(range(17), 3):
        probs = (high, middle, low)
        weights = (16-high, high-middle, middle-low, low)
        achieved = [sum(w for w,r in zip(weights,rows,strict=True) if r[3] >= goal) for goal in GOALS[1:]]
        if tuple(achieved) != probs:
            raise ValueError("wrong success probabilities")
        actual = sum(w*c for w,c in zip(weights,costs,strict=True))
        lower = sum(p*d for p,d in zip(probs,delta,strict=True))
        if actual != lower:
            raise ValueError("mixture misses lower bound")
        checks += 1
    return dict(goals=GOALS, charges=costs, increments=delta, mixtures=checks)


if __name__ == "__main__":
    print(*HEADER,sep="\t")
    for row in minimum():
        print(*row,sep="\t")
