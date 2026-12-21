"""Exact independent enumeration of all admissible last cuts per DP cell."""
from operator import itemgetter

from panel import require

MODES=("monge","rolling")


def boundaries(window,k,r):
    """Return strip lengths and the minimum upper bound using the full recurrence."""
    m=(len(window)+k-1)//k
    t=min(r,m)
    require(0<t and m<=r*r,"band limits")
    # Explicit sets per strip. Adjacent POS sets intersect only at a common
    # endpoint. Accumulate their union size while extending each suffix.
    labels=[{p for _,p,_ in window[i:i+k]} for i in range(0,len(window),k)]
    distinct=[]
    for j,values in enumerate(labels):
        repeated=int(j>0 and not values.isdisjoint(labels[j-1]))
        distinct.append((len(values),repeated))
    old={0:0}
    parents=[]
    for step in range(1,t+1):
        next_cost={}
        parent={}
        lo=max(step,m-(t-step)*r)
        hi=min(step*r,m-(t-step))
        for j in range(lo,hi+1):
            best=None
            seen=0
            for i in range(j-1,max(0,j-r)-1,-1):
                seen+=distinct[i][0]-(distinct[i+1][1] if i+1<j else 0)
                if i in old:
                    choice=(old[i]+(j-i)*seen,i)
                    if best is None or choice<best:
                        best=choice
            next_cost[j],parent[j]=best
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


def emit(window,k,sizes,reorder):
    """Repack only mixed, multi-strip bands. Track the actual rows reordered."""
    i=0
    for size in sizes:
        band=window[i:i+k*size]
        i+=len(band)
        count=len({p for _,p,_ in band})
        ops=reorder and count>1 and size>1
        if ops:
            band.sort(key=itemgetter(2,1,0))
        yield band,len(band) if ops else 0,count*size
    require(i==len(window),"leftover source")


def count_parts(rows,k):
    return sum(len({p for _,p,_ in rows[j:j+k]}) for j in range(0,len(rows),k))


def repartition(window,k,r,fallback,cuts):
    n=(len(window)+k-1)//k
    if fallback:
        sizes,goal=boundaries(window,k,r)
    else:
        sizes=[1]*n
        goal=count_parts(window,k)
    fixed=[min(r,n-i) for i in range(0,n,r)] if fallback else sizes
    shadow=shadow_parts=0
    for band,_,bound in emit(window,k,fixed,fallback):
        shadow+=bound
        shadow_parts+=count_parts(band,k)
    price=parts=work=0
    for band,ops,bound in emit(window,k,sizes,fallback):
        work+=ops
        price+=bound
        parts+=count_parts(band,k)
        for j in range(0,len(band),k):
            yield band[j:j+k]
    require(parts<=price==goal<=shadow and shadow_parts<=shadow,"uncertified fragments")
    for name,amount in dict(parts=parts,bound=price,uniform=shadow_parts,uniform_bound=shadow,
                            chosen=len(sizes) if fallback else 0,ops_rows=work,
                            changed=int(sizes!=fixed),regressed=int(parts>shadow_parts)).items():
        cuts[name]=cuts.get(name,0)+amount
