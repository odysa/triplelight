"""Exact reference placement for arbitrary intervals in each peer list.

Each query is (reverse, weight, selections). selections[i] contains the
half-open range of lexical ranks selected in peer i. Empty intervals
are legal. Group labels must be unique and ascending within each list.
This general solver runs only on the reference side. The physical
writer uses a linear-time specialization for full scans and points.
"""
from itertools import pairwise

from panel import require
from prefix_check import arrange


def check(groups,work):
    require(groups and all(row and all(x<y for x,y in pairwise(row)) for row in groups),
            "need nonempty increasing groups")
    for _,weight,box in work:
        require(weight>=0 and len(box)==len(groups),"invalid request")
        require(all(0<=a<=b<=len(g) for (a,b),g in zip(box,groups,strict=True)),
                "invalid interval")


def optimize(groups,work):
    """General interval objective, unlike the fast point special case."""
    work=tuple(work)
    check(groups,work)
    cost=None
    history=[]
    constant=0
    for j,g in enumerate(groups):
        d=len(g)
        # reverse_cuts[l][r] sums the prices of all reverse clips
        # covering gaps l through r. Other tables price boundary pairs.
        reverse_cuts=[[0]*(d+1) for _ in range(d+1)]
        native_cuts=[0]*(d+1)
        left=groups[j-1] if j else []
        m=len(left)
        native=[[0]*d for _ in left]
        reverse=[[0]*(d+1) for _ in range(m+1)]
        for rev,w,box in work:
            a,b=box[j]
            if a>=b:
                continue
            constant+=w
            if b-a>1:
                if rev:
                    reverse_cuts[a+1][b-1]+=w
                else:
                    native_cuts[a+1]+=w
                    native_cuts[b]-=w
            if j:
                x,y=box[j-1]
                if x<y:
                    if rev:
                        reverse[x][a]+=w
                        reverse[x][b]-=w
                        reverse[y][a]-=w
                        reverse[y][b]+=w
                    else:
                        native[y-1][a]+=w
        # Each reverse boundary reward covers a rectangle of ranks.
        for x in range(m):
            val=0
            for u in range(d):
                val+=reverse[x][u]
                reverse[x][u]=val+reverse[x-1][u]*(x>0)
        incoming=[(0,0)]*d
        if j:
            for u in range(d):
                incoming[u]=min((cost[x]-native[x][u]-reverse[x][u]*(left[x]<=g[u]),x)
                                for x in range(m))
        for i in range(1,d+1):
            native_cuts[i]+=native_cuts[i-1]
            for t in reversed(range(1,d)):
                reverse_cuts[i][t]+=reverse_cuts[i-1][t]+reverse_cuts[i][t+1]-reverse_cuts[i-1][t+1]
        weight=[native_cuts[x]+reverse_cuts[x][x] for x in range(d+1)]
        # Index gaps by 1..d-1, sentinel cuts 0 and d have no price.
        # Minimize the left half once for each possible interior gap.
        # A reverse clip crossing multiple cuts pays for only one.
        starts=[None]+[min((incoming[u][0]+weight[u]-reverse_cuts[u][s],u)
                        for u in range(s)) for s in range(1,d)]
        step=[]
        cost=[]
        for v in range(d):
            choices=[]
            if v==d-1:
                choices.append((incoming[0][0],0,-1))
            for u in range(v+1,d):
                choices.append((incoming[u][0]+weight[u]+weight[v+1]*(u>v+1),u,-1))
            for s in range(1,v+1):
                partial,u=starts[s]
                if u==0 and v==d-1:
                    continue
                choices.append((partial+weight[s]+weight[v+1]-reverse_cuts[s][v+1],u,s))
            score,u,s=min(choices)
            cost.append(score)
            step.append((incoming[u][1],u,s))
        history.append(step)
    total,v=min((n,i) for i,n in enumerate(cost))
    perm=[]
    for step in reversed(history):
        prev,u,s=step[v]
        ranks=tuple(range(len(step)))
        if s<0:
            perm.append(arrange(len(step),u,v))
        else:
            perm.append(ranks[u:s]+ranks[v+1:]+ranks[:u]+ranks[s:v+1])
        v=prev
    return total+constant,list(reversed(perm))
