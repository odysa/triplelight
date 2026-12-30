"""Enumerate assignments independently. All labels are zero-based."""
from collections import Counter,defaultdict
from functools import lru_cache
from itertools import accumulate,combinations,product
from json import dumps
from random import Random

from model import Snapshot,solve_with_margins
from general import General
from single import inspect,locate
from interval import Certificate,answer


def spans(values):
    out = []
    for g in values:
        if out and g==out[-1][1]:
            out[-1] = out[-1][0],g+1
        else:
            out.append((g,g+1))
    return tuple(out)


@lru_cache(None)
def colors(m):
    return tuple((0,)+w for w in product((0,1),repeat=m-1)) + (
        tuple(range(1,m+1)),tuple((7*i+1)%5 for i in range(m)),
        tuple(int(i%3==1) for i in range(m)))


def assignments(m,domains,degrees):
    classes = defaultdict(list)
    for rows in product(*(combinations(a,d) for a,d in zip(domains,degrees))):
        counts = [0]*m
        for r in rows:
            for g in r:
                counts[g] += 1
        classes[tuple(counts)].append(rows)
    return classes


def evaluate(stats,m,domains,degrees,counts,mats,convex,profiles=None,test_solve=False):
    ranges = tuple(spans(a) for a in domains)
    if test_solve:
        model = solve_with_margins(m,ranges,degrees,counts)
        assert model.rows in mats
        stats['from_margins'] += 1
    else:
        model = Snapshot(m,ranges,mats[0])
    low,high = model.extremes()
    for t,row in enumerate(model.rows):
        choices = {mat[t] for mat in mats}
        columns = list(zip(*choices))
        assert low[t]==tuple(map(min,columns)) and low[t] in choices
        assert high[t]==tuple(map(max,columns)) and high[t] in choices
        supported = model.supports(t)
        for j,a in enumerate(columns):
            assert sorted(set(a))==[x for x in supported if low[t][j]<=x<=high[t][j]]
    words = [tuple(g for row in mat for g in row) for mat in mats]
    general = General(model,(low,high))
    assert general.timeline.events<=2*(m+sum(map(len,ranges)))+model.n
    interval = Certificate(model,(low,high)) if convex else None
    stats['classes'] += 1
    stats['matrices'] += len(mats)
    if interval:
        stats['records'] += len(interval.records)
        stats['record_bound_hits'] += int(bool(model.n>1 and len(interval.records)==model.n-1))
    if profiles is None:
        profiles = colors(m)
    for w in profiles:
        columns = [tuple(w[g] for g in word) for word in words]
        actual = [tuple(accumulate(column,initial=0)) for column in columns]
        exact = tuple(vals[0] if len(set(vals))==1 else None for vals in zip(*actual))
        minima = tuple(map(min,zip(*columns)))
        witness = tuple(accumulate((w[g] for g in model.word),initial=0))
        wanted = witness,exact,minima
        got = general.price(w)
        assert got==wanted,("general",domains,mats,w,got,wanted)
        if interval:
            candidate = interval.price(w)
            assert candidate==wanted,("interval",domains,mats,w,candidate,wanted,
                                      interval.records,low,high)
        if test_solve:
            for j,value in enumerate(exact):
                floor = minima[j] if j<len(minima) else None
                assert inspect(model,w,j)==(value,floor)
                stats['single_tests'] += 1
        stats['prefixes'] += len(exact)
        stats['uncertain'] += sum(x is None for x in exact)
        stats['interior'] += sum(max(0,n-1) for n in degrees)
        stats['slot_minima'] += len(minima)
        if model.n<=18:
            expanded = [tuple((i,slot) for i,n in enumerate(occ) for slot in range(n))
                        for occ in columns]
            total = witness[-1]
            for r in range(total+2):
                owners = {row[r] if r<total else () for row in expanded}
                true = next(iter(owners)) if len(owners)==1 else None
                loc = answer(*got,r)
                assert loc==true,(r,mats,w,loc,true)
                if test_solve:
                    assert locate(model,w,r)==true
                    stats['single_locations'] += 1
                stats['ordinals'] += 1
                stats['unknown_ordinals'] += int(true is None)
                if true and None in exact:
                    stats['located_despite_ambiguity'] += 1


def specs(m,convex):
    for n in range(1,m+1):
        for a in combinations(range(m),n):
            if convex and a[-1]-a[0]+1!=n:
                continue
            for d in range(1,n+1):
                yield a,d


def sweep(m,r,convex):
    stats = Counter()
    for spec in product(tuple(specs(m,convex)),repeat=r):
        a,d = zip(*spec)
        stats['domain_degree_sets'] += 1
        for counts,mats in assignments(m,a,d).items():
            use_flow = stats['classes']%251==0
            evaluate(stats,m,a,d,counts,mats,convex,test_solve=use_flow)
    return stats


def sampled(convex,seed):
    rng = Random(seed)
    stats = Counter()
    for _ in range(360):
        m = rng.randrange(4,11)
        r = rng.randrange(2,7)
        pools,ds,rows = [],[],[]
        for i in range(r):
            size = rng.randint(0,4)
            if convex:
                start = rng.randint(0,m-size)
                labels = tuple(range(start,start+size))
            else:
                labels = tuple(sorted(rng.sample(range(m),size)))
            pools.append(labels)
            ds.append(rng.randint(0,size))
            rows.append(rng.sample(labels,ds[-1]))
        count = [0]*m
        for row in rows:
            for g in row:
                count[g] += 1
        mats = assignments(m,pools,ds)[tuple(count)]
        evaluate(stats,m,pools,ds,count,mats,convex,
                 profiles=[tuple(rng.randrange(6) for _ in range(m)) for _ in range(5)],
                 test_solve=True)
    return stats


def examples():
    cases = []
    for tag,m,pools,degrees,counts,w in [
            ("two-extremes-miss",11,[tuple(range(11))]*2,[7,7],
             [1,1,1,1,2,2,2,1,1,1,1],[1,1,1,1,1,2,0,1,1,1,1]),
            ("no-partition",5,[(0,1),(2,3,4),(1,2),(0,3)],[1,2,1,1],
             [1,1,1,1,1],[1,2,4,3,9]),
            ("same-slot-varied-offset",3,[(0,1),(2,),(0,1)],[1,1,1],
             [1,1,1],[1,2,5]),
            ("minimum-binds",2,[(0,1),(0,1)],[1,1],[1,1],[1,2]),
            ("empty",0,[],[],[],[]),
            ("all-empty",3,[(),(0,1,2),()],[0,0,0],[0,0,0],[1,2,3])]:
        rngs = tuple(spans(a) for a in pools)
        rows = solve_with_margins(m,rngs,degrees,counts)
        if tag=="two-extremes-miss":
            # Enumerate the only possible choices directly. The three
            # columns of count 2 have to be present in both rows.
            fixed = {4,5,6}
            other = set(range(11))-fixed
            mats = [(tuple(sorted(fixed.union(s))),tuple(sorted(fixed.union(other-set(s)))))
                    for s in combinations(sorted(other),4)]
        else:
            mats = assignments(m,pools,degrees)[tuple(counts)]
        stats = Counter()
        evaluate(stats,m,pools,degrees,counts,mats,tag!="no-partition",
                 profiles=[tuple(w)],test_solve=True)
        result = General(rows).price(w)
        if tag=="two-extremes-miss":
            lo,hi = rows.extremes()
            for threshold in (lo[0][4],hi[0][3]):
                assert len({sum(w[min(x,threshold)] for x in mat[0]) for mat in mats})==1
            assert sum(w[x] for x in lo[0][:4])==sum(w[x] for x in hi[0][:4])
            assert result[1][4] is None
        if tag=="no-partition":
            assert result[1][2]==5 and len(set(w))==len(w)
            assert General(rows).price((1,2,4,5,9))[1][2] is None
        if tag=="same-slot-varied-offset":
            assert answer(*result,3) is None
        if tag=="minimum-binds":
            assert answer(*result,0)==(0,0) and answer(*result,1) is None
        cases.append(dict(name=tag,mats=len(mats),prefixes=result[1],minima=result[2]))
    try:
        solve_with_margins(2,[((0,1),)],(2,),(1,1))
    except ValueError:
        pass
    else:
        raise AssertionError("infeasible accepted")
    return cases


if __name__=="__main__":
    assert __debug__
    print(dumps(dict(
        examples=examples(),
        convex={str((m,r)):sweep(m,r,True) for m,r in [(2,3),(3,3),(4,3)]},
        arbitrary={str((m,r)):sweep(m,r,False) for m,r in [(3,3),(4,2)]},
        wide_convex=sampled(True,865),
        wide_arbitrary=sampled(False,866)
    ),indent=2,sort_keys=True))
