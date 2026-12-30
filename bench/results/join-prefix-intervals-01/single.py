"""One prefix and one ordinal without building all time events."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import accumulate


def consistent(model,w,target,k,z):
    """Potential equations on labels with shared adjacent intervals coalesced."""
    groups = defaultdict(list)
    for g in range(model.m):
        groups[model.comp[g]].append(g)
    coverage = {}
    adj = [[] for _ in range(model.m)]

    def pair(g,h,kind):
        if kind==0:
            d = 0
        elif kind==1:
            d = w[h]-w[g]
        else:
            d = w[min(z,h)]-w[min(z,g)]
        adj[g].append((h,d))
        adj[h].append((g,-d))

    for t,ranges in enumerate(model.ranges):
        c = model.comp[model.m+t]
        terms = groups[c]
        if len(terms)<2:
            continue
        kind = 1 if t<target else 2 if t==target and k else 0
        key = c,kind
        if key not in coverage:
            coverage[key] = [0]*len(terms)
        delta = coverage[key]
        previous = None
        for start,end in ranges:
            left = bisect_left(terms,start)
            right = bisect_left(terms,end)
            if left<right:
                delta[left] += 1
                delta[right-1] -= 1
                if previous is not None:
                    pair(previous,terms[left],kind)
                previous = terms[right-1]
    for (c,kind),delta in coverage.items():
        terms = groups[c]
        for i,active in enumerate(accumulate(delta)):
            if active:
                pair(terms[i],terms[i+1],kind)

    potential = [None]*model.m
    for g in range(model.m):
        if potential[g] is not None:
            continue
        potential[g] = 0
        stack = [g]
        while stack:
            x = stack.pop()
            for h,d in adj[x]:
                value = potential[x]+d
                if potential[h] is None:
                    potential[h] = value
                    stack.append(h)
                elif potential[h]!=value:
                    return False
    return True


def inspect(model,w,cut):
    """Return exact prefix if certain and next-slot weight floor if present."""
    assert 0<=cut<=model.n
    witness = sum(w[g] for g in model.word[:cut])
    if cut==model.n:
        return witness,None
    t = bisect_right(model.offsets,cut)-1
    k = cut-model.offsets[t]
    lo,hi = model.extreme(t,False),model.extreme(t,True)
    u = lo[k]
    z = hi[k-1] if k else -1
    minimum = None
    homogeneous = True
    for g in model.supports(t):
        if u<=g<=hi[k]:
            if minimum is None or w[g]<minimum:
                minimum = w[g]
            if g<=z and w[g]!=w[z]:
                homogeneous = False
    assert minimum is not None
    if not homogeneous or not consistent(model,w,t,k,z):
        return None,minimum
    return witness,minimum


def locate(model,w,r):
    assert r>=0 and all(v>=0 for v in w)
    left = 0
    for i,g in enumerate(model.word):
        right = left+w[g]
        if r<right:
            value,floor = inspect(model,w,i)
            return (i,r-left) if value is not None and r-left<floor else None
        left = right
    return ()
