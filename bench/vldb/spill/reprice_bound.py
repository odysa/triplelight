"""Independent finite check of the two-band price formula.

Intervals here are arbitrary. They need not come from a physical
reader. Enumerate every capacity, protected count and allowance against
literal charges. This check deliberately covers zero ID payload.
"""
from functools import lru_cache
from itertools import chain


def intervals(n):
    return [(l,u) for u in range(1,n+1) for l in range(1,u+1)]


def overlap(total,h,d,x,y):
    residue = total-h*(x+y)
    if residue<0:
        return 0
    return min(residue//d if d else total, (total-h*max(x,y))//(d+h), total//(d+2*h))


def bound(total,h,d,a,pivot,band,budget):
    lo,hi = band
    if not pivot:
        if lo>budget:
            return 0
        return min(a,hi,budget,overlap(total,h,d,a,lo))
    left,right = pivot
    if left+lo>budget:
        return 0
    return min(a,right,hi,budget//2,budget-max(left,lo),
               overlap(total,h,d,a,left),overlap(total,h,d,left,lo))


def explicit(total,h,d,a,pivot,bands):
    points = [0]*(3*a+1)
    pivots = range(pivot[0],pivot[1]+1) if pivot else [a]
    targets = list(chain.from_iterable(range(x,y+1) for x,y in bands))
    for z in pivots:
        for y in targets:
            cost = z+y if pivot else y
            for r in range(1,min(a,z,y)+1):
                if pivot and h*(a+z)+d*r>total:
                    continue
                if h*(z+y)+d*r>total:
                    continue
                points[cost] = max(points[cost],r)
    for i in range(1,len(points)):
        points[i] = max(points[i-1],points[i])
    return points


@lru_cache(maxsize=1)
def verify():
    states = budgets = reached = jumps = 0
    h = 3
    for a in range(1,5):
        for target in range(a+1,2*a+2):
            for low in [None,*intervals(target-1)]:
                for pivot in [None,*intervals(a-1)]:
                    for d in (0,2):
                        for total in range((d+h)*a, (d+3*h)*a+1):
                            limit = min(2*a,total//(h+d))
                            bands = []
                            if low and low[0]<=limit:
                                bands.append((low[0],min(low[1],limit)))
                            if target<=limit:
                                bands.append((target,limit))
                            if not bands:
                                continue
                            actual = explicit(total,h,d,a,pivot,bands)
                            estimate = [max(bound(total,h,d,a,pivot,b,budget) for b in bands)
                                        for budget in range(len(actual))]
                            if actual!=estimate:
                                raise ValueError((total,h,d,a,pivot,bands,actual,estimate))
                            states += 1
                            budgets += len(actual)
                            reached += sum(v>0 for v in actual)
                            jumps += sum(x>0 and y>x+1 for x,y in zip(actual,actual[1:]))
    return dict(states=states,budgets=budgets,reached=reached,jumps=jumps)
