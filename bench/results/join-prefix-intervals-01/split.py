"""Optional SCC-local extrema. Routine returns the two tables for either compiler."""
from bisect import bisect_left
from collections import defaultdict
from heapq import merge

from model import Snapshot


def extrema(model):
    labels,rows = defaultdict(list),defaultdict(list)
    local = {}
    lo,hi = list(model.rows),list(model.rows)
    for g,c in enumerate(model.comp):
        if g<model.m:
            local[g] = len(labels[c])
            labels[c].append(g)
        else:
            rows[c].append(g-model.m)

    for c,ids in rows.items():
        terms = labels[c]
        if len(terms)<2:
            continue
        ranges,witness,fixed = [],[],[]
        for t in ids:
            admissible = []
            for x,y in model.ranges[t]:
                a,b = bisect_left(terms,x),bisect_left(terms,y)
                if a<b:
                    admissible.append((a,b))
            ranges.append(tuple(admissible))
            witness.append(tuple(local[g] for g in model.rows[t] if model.comp[g]==c))
            fixed.append(tuple(g for g in model.rows[t] if model.comp[g]!=c))
        if all(len(r)==1 for r in witness) and all(
                r==((0,len(terms)),) for r in ranges):
            # Every supported label occurs in some unit row. All unit rows
            # have the same domain. They can exchange complete contents.
            for j,t in enumerate(ids):
                lo[t] = tuple(merge(fixed[j],(terms[0],)))
                hi[t] = tuple(merge(fixed[j],(terms[-1],)))
            continue
        block = Snapshot(len(terms),ranges,witness)
        low,high = block.extremes()
        for j,t in enumerate(ids):
            lo[t] = tuple(merge(fixed[j],(terms[i] for i in low[j])))
            hi[t] = tuple(merge(fixed[j],(terms[i] for i in high[j])))
    return tuple(lo),tuple(hi)


def check(seed=864):
    from json import dumps
    from random import Random
    from check import spans
    from interval import Certificate

    rng = Random(seed)
    for step in range(512):
        m = rng.randint(1,10)
        r = rng.randint(1,10)
        pools,rows = [],[]
        for _ in range(r):
            n = rng.randint(0,m)
            a = rng.randint(0,m-n)
            domain = tuple(range(a,a+n)) if step%2 else tuple(sorted(rng.sample(range(m),n)))
            pools.append(spans(domain))
            rows.append(tuple(sorted(rng.sample(domain,rng.randint(0,n)))))
        s = Snapshot(m,pools,rows)
        assert extrema(s)==s.extremes()

    # Shared fixed incumbent in the middle of each private exchange pair.
    # The entire subgraph has one selected label on each side of that marker.
    m = 384
    rows = []
    ranges = []
    for x in range(0,m,3):
        rows.extend([(x,x+1),(x+1,x+2)])
        ranges.extend([((x,x+3),)]*2)
    s = Snapshot(m,ranges,rows)
    lo,hi = extrema(s)
    assert all(low==(i//2*3,i//2*3+1) and high==(i//2*3+1,i//2*3+2)
               for i,(low,high) in enumerate(zip(lo,hi)))
    cert = Certificate(s,(lo,hi))
    assert len(cert.records)==3*(m//3)
    w = tuple(1+int(i%3==1) for i in range(m))
    exact = cert.price(w)[1]
    assert all((mass is None)==(i%2==1) for i,mass in enumerate(exact))
    print(dumps(dict(random_instances=512,components=m//3,slots=s.n,
                     records=len(cert.records),ambiguous=sum(x is None for x in exact)),
                sort_keys=True,indent=2))


if __name__=='__main__':
    assert __debug__
    check()
