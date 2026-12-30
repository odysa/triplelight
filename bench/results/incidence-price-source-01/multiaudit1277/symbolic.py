"""Coefficient-independent test from actual observation groups."""
from collections import Counter,defaultdict
from itertools import combinations,combinations_with_replacement
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from oracle import Projection, lines, require


def margins(m,n):
    """One canonical labeling for every free piece with this shape."""
    by_sum=defaultdict(list)
    for values in combinations_with_replacement(range(1,m),n):
        by_sum[sum(values)].append(values[::-1])
    for asc in combinations_with_replacement(range(1,n),m):
        r=asc[::-1]
        for c in by_sum[sum(r)]:
            slack=tuple(sum(min(k,x) for x in c)-sum(r[:k]) for k in range(1,m))
            if min(slack)>0:
                yield r,c,slack


def corners(r,c,slack):
    """Theoretical full rectangles, as vertex masks. Only strict drops."""
    m=len(r)
    for k,g in enumerate(slack,1):
        if g!=1 or r[k-1]==r[k]:
            continue
        yield (1<<k)-1 | sum(1<<(m+j) for j,x in enumerate(c) if x>=k)
        yield sum(1<<i for i in range(k,m)) | sum(1<<(m+j) for j,x in enumerate(c) if x<=k)


def peel(worlds, visible, interior):
    projected=defaultdict(list)
    for w in worlds:
        projected[w&visible].append(w&interior)
    supports=set()
    for group in projected.values():
        if len(group)>1:
            supports.update(x^y for x,y in combinations(group,2))
    if not supports:
        return 0,0
    require(0 not in supports,"lost residual coordinates")
    unknown=interior
    rounds=0
    while unknown:
        forced=0
        for support in supports:
            current=support&unknown
            if current and current&(current-1)==0:
                forced|=current
        if not forced:
            return -1,unknown
        rounds+=1
        unknown^=forced
    return rounds,interior.bit_count()


def check(m,n):
    rowmask=(1<<m)-1
    universe=(1<<(m+n))-1
    allcells=(1<<(m*n))-1
    incident=lines(m,n)
    stats=Counter()
    for r,c,g in margins(m,n):
        data=Projection(r,c)
        allowed=list(corners(r,c,g))
        stats["fibers"]+=1
        stats["worlds"]+=len(data.worlds)
        for plan,known in enumerate(data.visible):
            unread=universe^plan
            rows,cols=unread&rowmask,unread&~rowmask
            stats["plans"]+=1
            if rows.bit_count()<2 or cols.bit_count()<2:
                require(len({x&known for x in data.worlds})==len(data.worlds),"thin ambiguity")
                stats["thin"]+=1
                continue
            i=(rows&-rows).bit_length()-1
            j=(cols&-cols).bit_length()-1
            interior=allcells&~(known|incident[i]|incident[j])
            rounds,d=peel(data.worlds,known,interior)
            one_defect=any(unread&~mask==0 for mask in allowed)
            require((rounds==0)==one_defect and rounds>=0,(r,c,plan,one_defect,rounds,d))
            if not rounds:
                stats["corner"]+=1
            else:
                stats["additive"]+=1
                stats["contrasts"]+=d
                stats["max_rounds"]=max(stats["max_rounds"],rounds)
    return stats


if __name__=="__main__":
    m,n=map(int,sys.argv[1:3])
    if len(sys.argv)==4:
        print(m,n,len(list(margins(m,n))))
    else:
        print(m,n,dict(sorted(check(m,n).items())))
