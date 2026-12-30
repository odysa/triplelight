"""Black-box contract checks for the separately supplied run-length planner."""
from hashlib import sha256
from itertools import combinations_with_replacement, groupby
from pathlib import Path
from runpy import run_path
from os import environ

from observations import require

ROOT=Path(__file__).resolve().parent
REVISION=environ.get("MARGIN_REVISION","current")
PIN,SOURCE = {
    "first": ("02e86bc50f1a5e1cf48482b0555e35284dc5fb253be611071c5bf74e49116d77",ROOT/"first.py"),
    "current": ("fc28e02da311b682576d87c294d7993cd1714e375ee9f3c2ca75530ffec2e97d",
                ROOT.parent/"margin1261"/"plan.py"),
}[REVISION]
require(sha256(SOURCE.read_bytes()).hexdigest()==PIN, "wrong planner")
_target = run_path(str(SOURCE))
Band,plan = _target["Band"],_target["plan"]


def axis(degrees, labels, prices, variant):
    # Preserve equality while varying signs and relative order of messages.
    terms = tuple(Band(d, (0 if t==0 else (-1)**t * (t+1)), p)
                  for d,t,p in zip(degrees,labels,prices,strict=True))
    order = list(range(len(terms)))
    if variant == 1:
        order.reverse()
    elif variant == 2:
        order.sort(key=terms.__getitem__)
    ranked = sorted(order,key=lambda i:-degrees[i])
    bands = [terms[i] for i in order]
    if variant!=1:
        bands = [item._replace(count=len(list(group))) for item,group in groupby(bands)]
    return terms, ranked, bands


def validate(rows,cols,matrices,a,b,prices,table,variant,truth):
    m,n = len(rows),len(cols)
    r,ranking,x = axis(rows,a,prices[:m],variant)
    c,_,y = axis(cols,b,prices[m:],variant)
    parts = plan(x,y)
    costs,order = table
    prev = picked = 0
    for piece in parts:
        s,t = piece.start,piece.stop
        require(s==prev and s<t<=m,"piece coverage",parts)
        prev = t
        local = 0
        if piece.kind=='forced':
            for k in range(s,t):
                expected = sum(1<<j for j,d in enumerate(cols) if d>k)
                require(all(q[ranking[k]]==expected for q in matrices),"forced rank",k,rows,cols)
        else:
            for i in ranking[s:t]:
                if piece.probe('row',r[i]):
                    local |= 1<<i
            for j,v in enumerate(c):
                if s<v.degree<t and piece.probe('col',v):
                    local |= 1<<(m+j)
        require(not picked&local and costs[local]==piece.cost,"local charge",x,y,piece,local)
        picked |= local
    require(prev==m and truth>>picked&1,"unsafe emitted witness",x,y,parts,picked)
    total = (1<<(m+n))-1
    left = (1<<m)-1
    for mask,field in [(total,'cost'), (left,'row_only'), (total^left,'col_only')]:
        best = next(p for p in order if not p&~mask and truth>>p&1)
        reported = sum(getattr(piece,field) for piece in parts)
        require(reported==costs[best],"incorrect compressed optimum",field,x,y,parts,best)


def rejected(m,n,groups):
    count = 0
    for a in combinations_with_replacement(range(n+1),m):
        for b in combinations_with_replacement(range(m+1),n):
            if (a[::-1],b[::-1]) in groups:
                continue
            try:
                plan([Band(x,x,x) for x in a],[Band(y,y,y) for y in b])
            except ValueError:
                count += 1
                continue
            raise AssertionError(("accepted infeasible margins",a,b))
    return count


def giant():
    t = 10**45+1
    axis = [Band(t,t,t,t-1),Band(1,1,1,2),Band(t+1,t+1,t+1)]
    piece, = plan(axis,axis)
    require((piece.cost,piece.row_only,piece.col_only)==(4,t+3,t+3),"large construction")
    r = [Band(1,1,2,t),Band(1,-1,3,t)]
    c = [Band(1,0,6),Band(2*t-1,-9,7)]
    piece, = plan(r,c)
    require((piece.cost,piece.row_only,piece.col_only)==(6,2*t,6),"long tied plateau")
    return t
