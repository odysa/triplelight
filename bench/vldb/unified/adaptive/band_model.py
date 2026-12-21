"""Use raw strip sets to recover optimal cuts with an independent forward DP."""
from operator import itemgetter
from itertools import pairwise

from panel import require

ELASTIC=("elastic","dynamic")
MODES=("monge","rolling",*ELASTIC)


def boundaries(window,k,r,elastic=False):
    """Return strip lengths and the minimum upper bound using the full recurrence."""
    m=(len(window)+k-1)//k
    t=min(r,m)
    require(0<t and m<=r*r,"band limits")
    # Explicit sets per strip. Adjacent POS sets intersect only at a common
    # endpoint. Accumulate their union size while extending each suffix.
    labels=[{p for _,p,_ in window[i:i+k]} for i in range(0,len(window),k)]
    prefix=[0]
    overlaps=[]
    pure=[]
    for j,values in enumerate(labels):
        repeated=int(j>0 and not values.isdisjoint(labels[j-1]))
        prefix.append(prefix[-1]+len(values)-repeated)
        overlaps.append(repeated)
        first=pure[-1] if j>0 and values==labels[j-1] else j
        pure.append(first if len(values)==1 else j+1)
    ordered=[]
    if elastic:
        # Latest OPS inversion. A band beginning at or after the
        # second row of that inversion may exceed the width limit.
        bound=0
        for i,row in enumerate(window):
            if i and window[i-1][2]>row[2]:
                bound=(i+k-1)//k
            if (i+1)%k==0 or i+1==len(window):
                ordered.append(bound)
    old={0:0}
    parents=[]
    for step in range(1,t+1):
        next_cost={}
        parent={}
        lo=step if elastic else max(step,m-(t-step)*r)
        hi=m-(t-step) if elastic else min(step*r,m-(t-step))
        first,last=min(old),max(old)
        for j in range(lo,hi+1):
            a=max(first,min(j-r,ordered[j-1]) if elastic else j-r)
            if a>last:
                break
            b=min(j-1,last)
            if elastic:
                # Removing a final strip decreases optimal price by
                # at least one. A singleton final band can be replaced
                # by splitting another. Thus only the first feasible
                # pure suffix can beat every later pure suffix.
                b=min(b,max(a,pure[j-1]))
            price=prefix[j]
            next_cost[j],parent[j]=min((old[i]+(j-i)*(price-prefix[i]+overlaps[i]),i)
                                         for i in range(a,b+1))
        old=next_cost
        parents.append(parent)
    j=m
    reverse=[]
    for parent in reversed(parents):
        i=parent[j]
        reverse.append(j-i)
        j=i
    require(j==0,"incomplete band path")
    return reverse[::-1],old[m]


def emit(window,k,sizes,reorder,elastic=False):
    """Repack only mixed, multi-strip bands. Track the actual rows reordered."""
    i=0
    for size in sizes:
        band=window[i:i+k*size]
        i+=len(band)
        count=len({p for _,p,_ in band})
        ops=reorder and count>1 and size>1
        if elastic and ops:
            ops=any(a[2]>b[2] for a,b in pairwise(band))
        if ops:
            band.sort(key=itemgetter(2,1,0))
        yield band,len(band) if ops else 0,count*size
    require(i==len(window),"leftover source")


def count_parts(rows,k):
    return sum(len({p for _,p,_ in rows[j:j+k]}) for j in range(0,len(rows),k))


def repartition(window,k,r,fallback,cuts,elastic=False):
    n=(len(window)+k-1)//k
    if fallback:
        sizes,goal=boundaries(window,k,r,elastic)
    else:
        sizes=[1]*n
        goal=count_parts(window,k)
    fixed=[min(r,n-i) for i in range(0,n,r)] if fallback else sizes
    shadow=shadow_parts=0
    for band,_,bound in emit(window,k,fixed,fallback):
        shadow+=bound
        shadow_parts+=count_parts(band,k)
    price=parts=work=0
    long=free=mixed=0
    for band,ops,bound in emit(window,k,sizes,fallback,elastic):
        length=(len(band)+k-1)//k
        if length>r:
            require(elastic and ops==0 and all(a[2]<=b[2] for a,b in pairwise(band)),
                    "unsorted long band")
            long+=1
            free+=length-r
            mixed+=int(band[0][1]!=band[-1][1])
        work+=ops
        price+=bound
        parts+=count_parts(band,k)
        for j in range(0,len(band),k):
            yield band[j:j+k]
    if elastic:
        for name,total in dict(long_bands=long,extended=free,mixed_long=mixed).items():
            cuts[name]=cuts.get(name,0)+total
    require(parts<=price==goal<=shadow and shadow_parts<=shadow,"uncertified fragments")
    for name,amount in dict(parts=parts,bound=price,uniform=shadow_parts,uniform_bound=shadow,
                            chosen=len(sizes) if fallback else 0,ops_rows=work,
                            changed=int(sizes!=fixed),regressed=int(parts>shadow_parts)).items():
        cuts[name]=cuts.get(name,0)+amount
