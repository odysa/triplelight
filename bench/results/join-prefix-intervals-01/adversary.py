"""Closed-form larger controls without enumerating large families."""
from json import dumps
from random import Random

from general import General
from interval import Certificate,answer
from model import Snapshot
from single import inspect


def wide(n):
    s = Snapshot(n,[((0,n),)]*n,[(g,) for g in range(n)])
    ex = s.extremes()
    c = Certificate(s,ex)
    g = General(s,ex)
    assert len(c.records)==n-1
    w = tuple((x+1)%3 for x in range(n))
    data = c.price(w)
    assert data==g.price(w)
    assert data[1]==(0,)+(None,)*(n-1)+(sum(w),)
    assert data[2]==(0,)*n
    assert all(answer(*data,r) is None for r in range(sum(w)))
    return dict(slots=n,interval_records=len(c.records),general_events=g.timeline.events)


def dense(d):
    n = 2*d
    s = Snapshot(n,[((0,n),)]*2,[tuple(range(0,n,2)),tuple(range(1,n,2))])
    ex = s.extremes()
    c = Certificate(s,ex)
    g = General(s,ex)
    assert len(c.records)==n-1
    tests = 0
    for singled in range(n):
        w = tuple(4 if v==singled else 2 for v in range(n))
        values = c.price(w)
        assert values==g.price(w)
        actual = values[1]
        wanted = [0]
        for x in range(1,n):
            if x<=d:
                wanted.append(None if singled<d+x else x*2)
            else:
                wanted.append(None if singled>=x-d else x*2+2)
        wanted.append(sum(w))
        assert actual==tuple(wanted)
        tests += len(wanted)
    return dict(slots=n,interval_records=len(c.records),closed_form_prefixes=tests)


def holes(m,r,seed):
    rng = Random(seed)
    ranges,rows = [],[]
    for _ in range(r):
        cuts = sorted(rng.sample(range(m+1),6))
        intervals = tuple(zip(cuts[::2],cuts[1::2]))
        labels = [x for a,b in intervals for x in range(a,b)]
        ranges.append(intervals)
        rows.append(tuple(sorted(rng.sample(labels,min(4,len(labels))))))
    s = Snapshot(m,ranges,rows)
    g = General(s)
    queries = 0
    for w in [tuple([2]*m),tuple(rng.randrange(5) for _ in range(m)),
              tuple(int(j<4) for j in range(m))]:
        _,exact,mins = g.price(w)
        for x in range(s.n+1):
            assert inspect(s,w,x)==(exact[x],mins[x] if x<s.n else None)
            queries += 1
    return dict(slots=s.n,scalar_vs_time_tree=queries,general_events=g.timeline.events)


if __name__=='__main__':
    assert __debug__
    print(dumps(dict(singletons=wide(64),dense=dense(64),holes=holes(48,16,864)),
               indent=2,sort_keys=True))
