"""Compare price-face compression to direct small closed sets and schedule sums."""

from collections import Counter, defaultdict
from itertools import product
from random import Random
import json


def require(ok, issue):
    if not ok:
        raise ValueError(issue)


def add(x,y):
    return tuple(a+b for a,b in zip(x,y,strict=True))


def le(x,y):
    return all(a<=b for a,b in zip(x,y,strict=True))


def best(rows):
    return tuple(map(min, zip(*rows, strict=True)))


def pareto(rows):
    result=set()
    for x in sorted(set(rows)):
        if not any(le(y,x) for y in result):
            result.add(x)
    return result


def raw_sums(rows,n,prune=True):
    rows=set(rows)
    out={(0,)*len(next(iter(rows)))}
    for _ in range(n):
        terms=(add(a,b) for a in out for b in rows)
        out=pareto(terms) if prune else set(terms)
    return out


def closed(n,edges):
    return [z for z in range(1<<n) if all((z>>i & 1)<=(z>>j & 1) for i,j in edges)]


def evaluate(groups,heights,D):
    # Each entry is a role and a list of owners. None is an always-purchased owner.
    row=[0]*4
    for reverse,owners in groups:
        purchased=[D if i is None else (heights[i] if reverse else D-heights[i])
                   for i in owners]
        values=sorted(purchased,reverse=True)
        for k in range(1,5):
            row[k-1]+=sum(values[:k])
    return tuple(row)


def fixture(rng,n,index):
    edges=[(i,j) for i in range(n) for j in range(i) if rng.randrange(5)==0]
    # A forced occurrence keeps the first cap constant on the multi-owner groups.
    groups=[]
    balance=[0]*n
    for _ in range(n+3):
        role=rng.randrange(2)
        ids=[rng.randrange(n) for _ in range(1+rng.randrange(3))]
        groups.append((role,(None,*ids)))
        for i in ids:
            balance[i]+=1 if role else -1
    paid=0
    for i in range(n):
        if index%3 and rng.randrange(3)==0:
            role=rng.randrange(2)
            groups.append((role,(i,)))
            balance[i]+=2 if role else -2
            paid |= 1<<i
        groups.extend([(balance[i]<0,(None,i))]*abs(balance[i]))
    table={mask:evaluate(groups,[(mask>>i)&1 for i in range(n)],1)
           for mask in closed(n,edges)}
    require(len({row[0]+row[3] for row in table.values()})==1, "paid price not constant")
    return groups,table,paid


def changes(table,n):
    affected=[0]*4
    for i in range(n):
        bit=1<<i
        contexts=[s for s in table if not s&bit and (s|bit) in table]
        if not contexts:
            continue
        small=min(contexts,key=int.bit_count)
        large=max(contexts,key=int.bit_count)
        require(all((small&s)==small and (s&large)==s for s in contexts), "extreme contexts")
        for k in range(4):
            def delta(s):
                return table[s|bit][k]-table[s][k]
            require(all(delta(large)<=delta(s)<=delta(small) for s in contexts), "diminishing returns")
            if delta(large) or delta(small):
                affected[k] |= bit
    return affected


def branch(table,n,counts):
    lo=best(table.values())
    opt=min(table,key=lambda x:(sum(table[x]),x))
    if table[opt]==lo:
        return {lo},0
    k=next(i for i in range(4) if table[opt][i]>lo[i])
    other=min(x for x,y in table.items() if y[k]==lo[k])
    bit=(opt^other)&-(opt^other)
    pieces=[]
    for z in (0,bit):
        child={x:y for x,y in table.items() if x&bit==z}
        require(0<len(child)<len(table), "uninformative branch")
        pieces.append(branch(child,n,counts))
    counts["branches"]+=1
    return (pieces[0][0]|pieces[1][0],1+max(p[1] for p in pieces))


def peel(table,n,counts):
    # Recompute context signs on each projection. Dict values preserve original lift costs.
    initial=pareto(table.values())
    active=list(range(n))
    while active:
        for i in active:
            bit=1<<i
            pairs=[(table[s],table[s|bit]) for s in table if not s&bit and s|bit in table]
            if all(le(x,y) for x,y in pairs):
                selected=0
            elif all(le(y,x) for x,y in pairs):
                selected=bit
            else:
                continue
            if pairs:
                counts["monotone_steps"]+=1
            table={s&~bit:row for s,row in table.items() if s&bit==selected or s^bit not in table}
            require(pareto(table.values())==initial, "incorrect monotone elimination")
            active.remove(i)
            break
        else:
            break


def anchored(table,anchors,n,counts,one=False):
    states=defaultdict(dict)
    for mask,cost in table.items():
        states[mask&anchors][mask]=cost
    representatives={}
    for s,rows in states.items():
        require(len({(v[0],v[-1]) for v in rows.values()})==1, "paid change outside anchors")
        affected=changes(rows,n)
        if one:
            require(not affected[1] or not affected[2], "missed unpaid changes")
        reps,depth=branch(rows,n,counts)
        require(pareto(reps)==pareto(rows.values()),"conditional representatives")
        if depth==0 and affected[1] and affected[2]:
            counts["compatible_two_varying"]+=1
        counts["max_depth"]=max(depth,counts["max_depth"])
        if one:
            require(depth==0, "single varying cap conflict")
        else:
            peel(rows,n,counts)
        # Upper envelope by separately maximizing the positive component changes.
        low=min(rows,key=int.bit_count)
        bound=list(rows[low])
        for i in range(n):
            bit=1<<i
            for k in range(4):
                bound[k]+=max([0]+[rows[s|bit][k]-rows[s][k] for s in rows
                                    if not s&bit and (s|bit) in rows])
        require(all(le(c,bound) for c in rows.values()), "unsafe upper envelope")
        representatives[s]=reps
    return states,representatives


def chain_sums(reps,j):
    layer={s:pareto(rows) for s,rows in reps.items()}
    for _ in range(j-1):
        layer={s:pareto(add(v,w) for v in rows for u,previous in layer.items()
                        if u&s==u for w in previous) for s,rows in reps.items()}
    return pareto(v for rows in layer.values() for v in rows)


def fractional(groups,table,states,n,j,rng):
    # The common denominator p is unrelated to the requested draw count j.
    p=rng.randrange(2,9)
    rows=[]
    for _ in range(j):
        group=states[rng.choice(list(states))]
        rows.extend(rng.choices(list(group),k=p))
    h=[sum(s>>i&1 for s in rows) for i in range(n)]
    scaled=evaluate(groups,h,p*j)
    total=(0,0,0,0)
    for r in range(1,p+1):
        rounded=[(x+p-r)//p for x in h]
        masks=[sum(1<<i for i,x in enumerate(rounded) if x>=k) for k in range(1,j+1)]
        require(all(s in table for s in masks), "threshold lost closure")
        charge=tuple(map(sum,zip(*(table[s] for s in masks))))
        require(charge==evaluate(groups,rounded,j), "top-k integer formula")
        total=add(total,charge)
    require(total==scaled, "fractional coarea")
    # The anchors are integral. Their interval representatives jointly attain all minima.
    anchors=0
    for state in states:
        anchors |= state
    require(all(not h[i]%p for i in range(n) if anchors>>i&1), "noninteger anchor")
    reps=[]
    for k in range(1,j+1):
        state=sum(1<<i for i,x in enumerate(h) if (anchors>>i&1) and x>=p*k)
        cheapest=best(states[state].values())
        require(cheapest in states[state].values(), "missing common minimizer")
        reps.append(cheapest)
    require(le(tuple(p*sum(xs) for xs in zip(*reps)), scaled), "rounding increased a cap")


def random_faces():
    rng=Random(344)
    counts=Counter()
    for index in range(280):
        n=3+index%4
        groups,table,paid=fixture(rng,n,index)
        affected=changes(table,n)
        require(affected[0]|affected[3]==paid, "paid kernel")
        extra=min((paid|affected[k] for k in (1,2)),key=int.bit_count)
        _,general=anchored(table,paid,n,counts)
        states,single=anchored(table,extra,n,counts,True)
        for j in (1,2,3):
            expected=raw_sums(table.values(),j)
            require(expected==chain_sums(general,j)==chain_sums(single,j), "schedule frontier")
            fractional(groups,table,states,n,j,rng)
            counts["draw_counts"]+=1
        counts["faces"]+=1
        counts["closed_sets"]+=len(table)
    return dict(counts)


def grouped():
    counts=Counter()
    # Two uniform groups, one individual, internal order optional.
    for a,b,internal,link in product((2,3),(2,3),range(4),range(4)):
        group=[list(range(a)),list(range(a,a+b)),[a+b]]
        edges=[]
        for u,v in ((0,1),(1,0)):
            if internal>>u&1:
                edges.extend(zip(group[u][1:],group[u]))
        links=[[],[(2,0)],[(0,2),(2,1)],[(0,1)]][link]
        for i,j in links:
            edges.extend(product(group[i],group[j]))
        raw=defaultdict(set)
        for z in closed(a+b+1,edges):
            u,v,w=[sum(z>>i&1 for i in members) for members in group]
            status=(0 if not u else 1 if u<a else 2, 0 if not v else 1 if v<b else 2,w)
            raw[status].add(2*u-4*v+6*w)
        for j in (1,2,3,4):
            exact=raw_sums({(x,) for vals in raw.values() for x in vals},j,False)
            compressed=set()
            def visit(remaining,start,total):
                if not remaining:
                    compressed.add((total,))
                    return
                for state in raw:
                    if state==start or not le(start,state):
                        continue
                    for n in range(1,remaining+1):
                        lo,hi=[],[]
                        for status,size in zip(state[:2],(a,b)):
                            lo.append((0,1,size)[status]*n)
                            hi.append((0,size-1,size)[status]*n)
                        for i in range(lo[0],hi[0]+1):
                            for k in range(lo[1],hi[1]+1):
                                visit(remaining-n,state,total+2*i-4*k+6*n*state[2])
            visit(j,(-1,-1,-1),0)
            require(exact==compressed, "group totals lost an attainable point")
            counts["schedule_sets"]+=1
        counts["orders"]+=1
    for n in range(1,101):
        least=next(j for j in range(1,26) if (11*n*j)%25==0)
        require(all(((11*n*j)%25==0)==(j%least==0) for j in range(1,101)), "identical products")
        counts["repeated_trades"]+=1
    return dict(counts)


if __name__=="__main__":
    print(json.dumps(dict(faces=random_faces(),groups=grouped()), sort_keys=True,indent=2))
