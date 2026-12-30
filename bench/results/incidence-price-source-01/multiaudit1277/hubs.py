"""Tiny independent demonstration of a compressed batch cut per pivot."""
from collections import defaultdict, deque
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from oracle import Projection, subset_sums, require
from symbolic import corners


def mincut(edges):
    """Residual source set of a minimum cut on a tiny integer network."""
    graph=defaultdict(lambda:defaultdict(int))
    for u,v,c in edges:
        graph[u][v]+=c
    while True:
        pred={"s":None}
        queue=deque(["s"])
        while queue and "t" not in pred:
            u=queue.popleft()
            for v,c in graph[u].items():
                if c and v not in pred:
                    pred[v]=u
                    queue.append(v)
        if "t" not in pred:
            return set(pred)
        path=[]
        v="t"
        while v!="s":
            u=pred[v]
            path.append((u,v))
            v=u
        amount=min(graph[u][v] for u,v in path)
        for u,v in path:
            graph[u][v]-=amount
            graph[v][u]+=amount


def local(rows,cols,price,pairs):
    """Price cover at a pivot using one hub per separating coordinate."""
    m,n=len(rows),len(cols)
    d=len(pairs)
    large=sum(price)+1
    base=[("s",i,price[i]) for i in range(m)]
    base+=[(m+j,"t",price[m+j]) for j in range(n)]
    for r in range(m):
        for c in range(n):
            edges=list(base)
            for k,(a,b) in enumerate(pairs,m+n):
                edges.extend((i,k,large) for i in range(m) if a[i]!=a[r])
                edges.extend((k,m+j,large) for j in range(n) if b[j]!=b[c])
            inside=mincut(edges)
            paid=sum(1<<i for i in range(m) if i not in inside)
            paid+=sum(1<<(m+j) for j in range(n) if m+j in inside)
            yield paid
    slack=tuple(sum(min(i,c) for c in cols)-sum(rows[:i]) for i in range(1,m))
    for omitted in corners(rows,cols,slack):
        yield ((1<<(m+n))-1)^omitted


def pieces(rows,cols,prices,pairs):
    m=len(rows)
    order=sorted(range(m),key=rows.__getitem__,reverse=True)
    zero=0
    paid=0
    for k in range(1,m+1):
        if sum(rows[i] for i in order[:k])!=sum(min(c,k) for c in cols):
            continue
        rr=order[zero:k]
        cc=[j for j,c in enumerate(cols) if zero<c<k]
        if cc:
            fixed=sum(c>=k for c in cols)
            r=[rows[i]-fixed for i in rr]
            c=[cols[j]-zero for j in cc]
            labels=rr+[m+j for j in cc]
            price=[prices[i] for i in labels]
            sub=[([a[i] for i in rr],[b[j] for j in cc]) for a,b in pairs]
            costs=subset_sums(price,int.__add__)
            pick=min(local(r,c,price,sub),key=costs.__getitem__)
            paid|=sum(1<<label for i,label in enumerate(labels) if pick>>i&1)
        zero=k
    return paid


def test():
    from crosscheck import core, synthetic
    total=plans=0
    for name,r,c,rp,cp,cells,pairs in (*core(),*synthetic()):
        if pairs is None:
            continue
        data=Projection(r,c)
        score=data.evaluate(cells)
        valid=data.valid(score)
        costs=subset_sums(rp+cp,int.__add__)
        plan=pieces(r,c,rp+cp,pairs)
        require(plan in valid,(name,plan,data.conflict(plan,score)))
        require(costs[plan]==min(costs[p] for p in valid),(name,plan,costs[plan]))
        total+=1
        plans+=len(costs)
    print("coordinate hubs",total,"cases",plans,"candidate posting masks")


if __name__=="__main__":
    test()
