"""Independent counter of descriptor depths and full mixed-cost predecessor search."""
from collections import deque
from itertools import accumulate, pairwise
from operator import itemgetter

import band_model
from panel import require

MODES=("overlap","sliding")


def limits(window,k,base):
    objects=[(o,o) for _,_,o in window]
    def span(data):
        return min(row[0] for row in data),max(row[1] for row in data)
    leaves=[span(objects[i:i+k]) for i in range(0,len(objects),k)]
    n=len(leaves)
    first=[0]*(n+1)
    width=1
    while width<=n:
        intervals=[(at,*span(leaves[at:at+width]))
                   for at in range((-base)%width,n-width+1,width)]
        points=sorted({x for _,a,b in intervals for x in (a,b) if a!=b})
        rank={x:i for i,x in enumerate(points)}
        depth=[0]*len(points)
        active=deque()
        for at,a,b in intervals:
            if a==b:
                continue
            axis=range(rank[a],rank[b]+1)
            active.append((at,axis))
            for i in axis:
                depth[i]+=1
            while max(depth)>2:
                j,old=active.popleft()
                first[at+width]=max(first[at+width],j+1)
                for i in old:
                    depth[i]-=1
        width*=64
    return list(accumulate(first,max))


def priority(lo,hi):
    """Middle-boundary tie order of the linear-space implementation."""
    if hi>lo+1:
        mid=(lo+hi)//2
        yield mid
        yield from priority(lo,mid)
        yield from priority(mid,hi)


def choose(window,k,r,first):
    """Full DP with one extra tie word. Never use the Rust Monge shortcuts."""
    n=len(first)-1
    t=min(n,r)
    bits=n.bit_length()
    shifts={step:pos*bits for pos,step in enumerate(reversed(list(priority(0,t))))}
    labels=[{p for _,p,_ in window[i:i+k]} for i in range(0,len(window),k)]
    direct=[0,*accumulate(map(len,labels))]
    shared=[0]+[int(not a.isdisjoint(b)) for a,b in pairwise(labels)]
    prefix=[0,*accumulate(len(v)-x for v,x in zip(labels,shared,strict=True))]
    old={0:(0,0)}
    for step in range(1,t+1):
        current={}
        last=max(old)
        for j in range(step,n-(t-step)+1):
            start=max(step-1,min(j-r,first[j]))
            if start>last:
                break
            best=None
            for i in range(start,min(j-1,last)+1):
                price=(direct[j]-direct[i] if i>=first[j] else
                       (j-i)*(prefix[j]-prefix[i]+shared[i]))
                v,key=old[i]
                proposal=(v+price,key)
                if best is None or proposal<best:
                    best=proposal
            value,key=best
            current[j]=(value,key if step==t else key | (j<<shifts[step]))
        old=current
    cost,code=old[n]
    path=[0,*[(code>>shifts[j])&((1<<bits)-1) for j in range(1,t)],n]
    return path,cost


def repartition(window,k,r,base,cuts):
    n=(len(window)+k-1)//k
    first=limits(window,k,base)
    path,goal=choose(window,k,r,first)
    fixed=[min(r,n-i) for i in range(0,n,r)]
    shadow=shadow_parts=0
    for band,_,bound in band_model.emit(window,k,fixed,True):
        shadow+=bound
        shadow_parts+=band_model.count_parts(band,k)
    work=price=parts=direct=kept=barriers=0
    for i,j in pairwise(path):
        band=window[k*i:k*j]
        if i>=first[j]:
            price+=band_model.count_parts(band,k)
            direct+=1
            if any(x[2]>y[2] for x,y in pairwise(band)):
                barriers+=1
                kept+=len(band)
        else:
            require(j-i<=r,"transposition exceeded width")
            price+=(j-i)*len({p for _,p,_ in band})
            work+=len(band)
            band.sort(key=itemgetter(2,1,0))
        parts+=band_model.count_parts(band,k)
        for at in range(0,len(band),k):
            yield band[at:at+k]
    require(parts<=price==goal<=shadow and shadow_parts<=shadow,"mixed charge")
    for name,amount in dict(parts=parts,bound=price,uniform=shadow_parts,uniform_bound=shadow,
                            chosen=len(path)-1,ops_rows=work,direct=direct,
                            unordered=barriers,unordered_rows=kept,
                            changed=int([j-i for i,j in pairwise(path)]!=fixed or barriers>0),
                            regressed=int(parts>shadow_parts)).items():
        cuts[name]=cuts.get(name,0)+amount
