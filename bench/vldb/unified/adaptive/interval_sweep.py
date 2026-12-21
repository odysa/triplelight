"""Exact interval placement with range minima instead of pair tables.

The quadratic solver provides a separate check. Structural formulas
apply to arbitrary nonnegative clips, independent of future requests.
"""
from collections import Counter
from itertools import accumulate

from interval_check import check
from prefix_check import arrange


class Minimum:
    """Add to a range and return the lowest (price, witness) in a range."""
    def __init__(self,items):
        self.size=1<<(len(items)-1).bit_length()
        self.best=[(float("inf"),)]*(2*self.size)
        self.delay=[0]*(2*self.size)
        self.best[self.size:self.size+len(items)]=items
        for i in reversed(range(1,self.size)):
            self.best[i]=min(self.best[2*i],self.best[2*i+1])

    def add(self,lo,hi,amount):
        self._visit(lo,hi,amount,1,0,self.size)

    def get(self,lo,hi):
        return self._visit(lo,hi,None,1,0,self.size)

    def _visit(self,lo,hi,delta,i,start,end):
        if hi<=start or end<=lo:
            return (float("inf"),)
        if lo<=start and end<=hi:
            if delta is not None:
                cost,*item=self.best[i]
                self.best[i]=(cost+delta,*item)
                self.delay[i]+=delta
            return self.best[i]
        mid=(start+end)//2
        left=self._visit(lo,hi,delta,2*i,start,mid)
        right=self._visit(lo,hi,delta,2*i+1,mid,end)
        if delta is None:
            cost,*item=min(left,right)
            return (cost+self.delay[i],*item)
        cost,*item=min(self.best[2*i],self.best[2*i+1])
        self.best[i]=(cost+self.delay[i],*item)
        return self.best[i]


def connect(previous,group,prices,work,i):
    """A reverse clip is a rectangle of endpoint ranks, restricted
    by the ordered labels. A native gain applies at a single point.
    """
    active=[[] for _ in range(len(group)+1)]
    points=[Counter() for _ in group]
    for reverse,weight,box in work:
        (a,b),(x,y)=box[i-1],box[i]
        if a==b or x==y:
            continue
        if reverse:
            active[x].append((a,b,-weight))
            active[y].append((a,b,weight))
        else:
            points[x][b-1]+=weight
    raw=[(p,v) for v,p in enumerate(prices)]
    index=Minimum(raw)
    fallback=min(raw)
    start=[]
    limit=0
    for u,label in enumerate(group):
        for change in active[u]:
            index.add(*change)
        while limit<len(previous) and previous[limit]<=label:
            limit+=1
        best=min(fallback,index.get(0,limit))
        for v,gain in points[u].items():
            cost,_=index.get(v,v+1) if v<limit else raw[v]
            best=min(best,(cost-gain,v))
        start.append(best)
    return start


def halves(items,clips):
    """For each t, minimize cost[s] minus reverse demand crossing
    both gaps s,t, over s<t. The earlier gap s covers the lower
    endpoint test so only expiration at t needs to be scheduled.
    """
    n=len(items)
    index=Minimum(items)
    expires=[[] for _ in range(n+1)]
    for first,stop,weight in clips:
        index.add(first,n,-weight)
        expires[stop].append((first,n,weight))
    result=[None]
    for t in range(1,n+1):
        for change in expires[t]:
            index.add(*change)
        result.append(index.get(0,t))
    return result


def layer(entry,work,i):
    n=len(entry)
    demand=[0]*(n+1)
    clips=[]
    constant=0
    for reverse,weight,box in work:
        a,b=box[i]
        constant+=weight*(a<b)
        if b>a+1:
            demand[a+1]+=weight
            demand[b]-=weight
            if reverse:
                clips.append((a+1,b,weight))
    gap=list(accumulate(demand))
    first=halves([(p+gap[u],u) for u,(p,_) in enumerate(entry)],clips)
    second=halves([(float("inf"),0,0)]+[
        (first[s][0]+gap[s],first[s][1],s) for s in range(1,n)],clips)
    suffix=(float("inf"),0,-1)
    costs=[]
    witness=[]
    for v in reversed(range(n)):
        if v==n-1:
            best=(entry[0][0],0,-1)
        else:
            cyclic=(entry[v+1][0]+gap[v+1],v+1,-1)
            best=min(cyclic,(suffix[0]+gap[v+1],*suffix[1:]))
            suffix=min(suffix,cyclic)
        if v:
            partial,start,gap_index=second[v+1]
            best=min(best,(partial+gap[v+1],start,gap_index))
        value,u,s=best
        costs.append(value)
        witness.append((entry[u][1],u,s))
    return constant,list(reversed(costs)),list(reversed(witness))


def optimize(groups,work):
    work=tuple(work)
    check(groups,work)
    layers=[]
    total=0
    prices=None
    for i,group in enumerate(groups):
        incoming=connect(groups[i-1],group,prices,work,i) if i else [(0,0)]*len(group)
        base,prices,witness=layer(incoming,work,i)
        total+=base
        layers.append(witness)
    cost,v=min((p,v) for v,p in enumerate(prices))
    solution=[]
    for options in reversed(layers):
        prev,u,s=options[v]
        ranks=tuple(range(len(options)))
        if s<0:
            solution.append(arrange(len(ranks),u,v))
        else:
            solution.append(ranks[u:s]+ranks[v+1:]+ranks[:u]+ranks[s:v+1])
        v=prev
    return total+cost,list(reversed(solution))
