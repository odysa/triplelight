"""Tiny exact observation oracle and independent switch-certificate checks."""
from collections import deque
from itertools import pairwise, product
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import cells,corners,members,page_union,pieces,require,slack


def delta(w, i, h, j, b):
    return w[i][j]+w[h][b]-w[i][b]-w[h][j]


def path(x,y,a,b,attach):
    p = x if x in (a,b) else attach(x)
    q = y if y in (a,b) else attach(y)
    return [(i,h) for i,h in pairwise((x,p,q,y)) if i!=h]


def witness(r,c,w,rows,cols,paid):
    U = [i for i,z in enumerate(rows) if z & ~paid]
    V = sorted((j for j,z in enumerate(cols) if z & ~paid),key=c.__getitem__)
    if min(len(U),len(V))<2:
        return None
    cuts = [k for k in range(1,len(r)) if r[k-1]>r[k] and slack(r,c,k)==1]
    L = lambda i: max((k for k in cuts if k<=i),default=0)
    H = lambda i: min((k for k in cuts if k>i),default=len(r))
    first,last,low,high = U[0],U[-1],V[0],V[-1]
    if c[high]<=L(first) or c[low]>=H(last):
        return None
    bad = next(((i,j) for i,j in product(U,V) if delta(w,first,i,low,j)),None)
    if bad is None:
        return None
    r0,r1,c0,c1 = first,bad[0],low,bad[1]
    attach_r = lambda i: first if c[low]<H(i) else last
    for a,b in path(r0,r1,first,last,attach_r):
        attach_c = lambda j: low if c[j]>L(min(a,b)) else high
        for j,k in path(c0,c1,low,high,attach_c):
            if delta(w,a,b,j,k):
                missing = [p&~paid for p in (rows[a],rows[b],cols[j],cols[k])]
                return (a,b,j,k),page_union(p&-p for p in missing)
    raise AssertionError("nonzero sum without witness")


def check_existence(switch,fillings,n):
    i,h,j,k=switch
    a=(1<<(i*n+j)) | (1<<(h*n+k))
    b=(1<<(i*n+k)) | (1<<(h*n+j))
    return any((f & (a|b))==a and (f^a^b) in fillings for f in fillings)


def price(mask,cost):
    return sum(cost[x] for x in members(mask))


def dual(r,c,w,rows,cols,cost,truth,fillings):
    cap=list(cost)
    paid=sum(1<<i for i,x in enumerate(cost) if x==0)
    records=[]
    while True:
        hit=witness(r,c,w,rows,cols,paid)
        if hit is None:
            break
        switch,edge=hit
        require(check_existence(switch,fillings,len(cols)),("switch",switch))
        require(not paid&edge and 1<=edge.bit_count()<=4,"size")
        increment=min(cap[p] for p in members(edge))
        require(increment>0,"zero increment")
        records.append((edge,increment))
        for p in members(edge):
            cap[p]-=increment
            if cap[p]==0:
                paid|=1<<p
    for p,limit in enumerate(cost):
        require(sum(x for e,x in records if e>>p&1)<=limit,"capacity")
    for e,_ in records:
        require(all(e&b for b in truth),"missing obstruction")
    lower=sum(x for _,x in records)
    optimum=min(price(b,cost) for b in truth)
    upper=price(paid,cost)
    require(paid in truth and lower<=optimum<=upper<=4*lower,"dual bound")
    return len(records),upper,optimum


def compressed_cut(r,c,w,rows,cols,cost):
    # Edmonds-Karp on the layered network. Inputs have disjoint page roles.
    po=len(cost)
    source,sink=po+len(r)+len(c),po+len(r)+len(c)+1
    inf=sum(cost)+1
    row_pages=page_union(rows)
    col_pages=page_union(cols)
    require(not row_pages & col_pages,"overlap")
    best=min(price(row_pages,cost),price(col_pages,cost))
    for u,v,_,_ in corners(r,c):
        need=page_union(p for i,p in enumerate(rows) if not (u>>i)&1)
        need|=page_union(p for j,p in enumerate(cols) if not (v>>j)&1)
        best=min(best,price(need,cost))
    for a,b in product(range(len(r)),range(len(c))):
        cap=[[0]*(sink+1) for _ in range(sink+1)]
        for i,row in enumerate(rows):
            for p in members(row):
                cap[source][p]=cost[p]
                cap[p][po+i]=inf
        for j,col in enumerate(cols):
            for p in members(col):
                cap[p][sink]=cost[p]
                cap[po+len(r)+j][p]=inf
        for i,j in product(range(len(r)),range(len(c))):
            if delta(w,a,i,b,j):
                cap[po+i][po+len(r)+j]=inf
        flow=0
        while True:
            via={source:None}
            queue=deque([source])
            while queue:
                x=queue.popleft()
                for y,z in enumerate(cap[x]):
                    if z and y not in via:
                        queue.append(y)
                        via[y]=x
            if sink not in via:
                break
            steps=[]
            y=sink
            while y!=source:
                x=via[y]
                steps.append((x,y))
                y=x
            amount=min(cap[x][y] for x,y in steps)
            for x,y in steps:
                cap[x][y]-=amount
                cap[y][x]+=amount
            flow+=amount
        best=min(best,flow)
    return best


def main():
    trials=cuts=records=0
    layouts=[((1,3,2),(12,20,16)),((1,1,3),(4,4,8)),
             ((1,2,4),(1,2,4)),((3,5,6),(9,17,18)),((0,3,5),(7,0,8))]
    for (r,c),fillings in pieces(3,3).items():
        for rows,cols in layouts:
            for seed in range(12):
                cost=(2,1,5,3,4) if seed%2 else (0,1,2,3,4)
                w=[[(i*i+seed*j+(1+seed)*i*j+3*j*j)%7-3 for j in range(3)] for i in range(3)]
                scores={f:sum(w[p//3][p%3] for p in members(f)) for f in fillings}
                truth=set()
                for paid in range(1<<len(cost)):
                    u=sum(1<<i for i,z in enumerate(rows) if z&~paid)
                    v=sum(1<<j for j,z in enumerate(cols) if z&~paid)
                    hidden=cells(u,v,3)
                    seen={}
                    if all(seen.setdefault(f&~hidden,x)==x for f,x in scores.items()):
                        truth.add(paid)
                require(all((witness(r,c,w,rows,cols,b) is None)==(b in truth)
                            for b in range(1<<len(cost))),"separation")
                count,_,opt=dual(r,c,w,rows,cols,cost,truth,fillings)
                records+=count
                if not page_union(rows)&page_union(cols):
                    cuts+=1
                    require(compressed_cut(r,c,w,rows,cols,cost)==opt,"layered cut")
                trials+=1
    print("certificates",trials,32*trials,cuts,records,sep="\t")


if __name__=="__main__":
    main()
