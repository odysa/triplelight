"""Independent finite checks of the two-unpaid-cap construction."""

from array import array
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from math import comb, gcd
import json


def require(ok, issue):
    if not ok:
        raise ValueError(issue)


def plus(*rows):
    return tuple(map(sum, zip(*rows, strict=True)))


def minus(x, y):
    return tuple(a-b for a, b in zip(x, y, strict=True))


def cap(h):
    return tuple(sum(n*min(i,k) for i,n in enumerate(h,1)) for k in range(1,5))


def inverse(y):
    slopes = minus(y, (0, *y[:-1]))
    return minus(slopes, (*slopes[1:], 0))


def layout(weights, target, D):
    a = sum(weights)
    require(len(weights) % 2 == 0 and len(weights) <= a, "parity or copies")
    require(all(x >= 0 and x % 2 == 0 for x in weights), "weights")
    require(0 < target < a and not target % 2, "target")
    L, R = 600+4*D, 4*a
    c = (4*R, 7*R, 9*R, 10*R)
    b = tuple(L*x+y for x,y in zip(c, (0,2,2,0)))
    origin = plus(b, c, (0,-target,target,0))
    blocks = [((16*x+8,2,3*x+2,10*x+1), (15*x+8,3*x+2,2,11*x+1)) for x in weights]
    left = (256*R,256*R,256*R,256*R+1)
    right = inverse(minus(origin, plus(cap(left), *(cap(f) for f,r in blocks))))
    for f, delta in ((left, (-4*R,target-7*R,0,6*R)),
                     (right, (12*R,0,a-target-9*R,-10*R))):
        blocks.append((f, inverse(plus(cap(f),delta))))
    costs = [(cap(f),cap(r)) for f,r in blocks]
    require(plus(*(f for f,r in costs)) == origin, "all forward")
    require(plus(*(tuple(map(min,zip(f,r))) for f,r in costs)) == b, "independent floors")
    value = Fraction(origin[0]+origin[3],b[0]+b[3])
    require(value == Fraction(L+1,L), "price bound")
    require(plus(origin,(0,target,-target,0)) ==
            minus(tuple(value*x for x in b), (0,Fraction(2,L),Fraction(2,L),0)), "slacks")
    return blocks, b, value


def private(f,r):
    for h in (f,r):
        require(h[0]>=8 and min(h)>0 and tuple(x%2 for x in h)==(0,0,0,1), "histogram")
    delta = minus(cap(r),cap(f))
    S = max(map(abs,delta))
    require(f[0]>=16*S+8 and f[3]>=10*S+1 and not delta[3]%8, "mask hypotheses")
    tail = 4*S+2
    first = [f[0]-3*tail, tail, tail, tail]
    per = delta[3]//4
    last = [x + sum(f[max(1,j):])-sum(r[max(1,j):])+per for j,x in enumerate(first)]
    require(sum(last)==r[0] and min(last)>=2 and all(n%2==0 for n in last), "reverse split")
    return first,last


def analytic_masks(f,r):
    private_f, private_r = private(f,r)
    def evaluate(h, p, bits):
        initial = sum(x for j,x in enumerate(p) if bits >> j & 1)
        return tuple(initial + sum(n*min((bits&((1<<i)-1)).bit_count(), k)
                                   for i,n in enumerate(h[1:],2)) for k in range(1,5))
    masks = []
    for bits in range(16):
        row = plus(evaluate(f, private_f, 15^bits), evaluate(r, private_r, bits))
        masks.append(row)
    require(masks[0]==cap(f) and masks[15]==cap(r), "ends")
    lo,hi = sorted((masks[0][-1],masks[15][-1]))
    require(all(lo<=m[-1]<=hi and all(m[k]>max(masks[0][k],masks[15][k]) for k in range(3))
                for m in masks[1:15]), "proper mixed choice")
    return masks


class Tree:
    """Grow trees by one arc per fresh vertex. Store a unique successor or a branch flag."""

    def __init__(self,n):
        self.sides = [array('i'), array('i')]
        self.degree = bytearray()
        self.cursor = 0
        for j in range(n):
            self.add(j-1 if j else None, 0)
        self.parts = n

    def add(self, parent, reverse):
        new = len(self.degree)
        self.degree.append(0)
        for row in self.sides:
            row.append(-1)
        if parent is not None:
            require(0<=parent<new, "tree attachment")
            self.degree[parent]+=1
            self.degree[new]+=1
            for row,u,v in ((self.sides[reverse],parent,new),(self.sides[1-reverse],new,parent)):
                row[u] = v if row[u]==-1 else -2
        return new

    def side(self,h,p,role):
        v = self.add(self.cursor,role)
        self.cursor+=1
        roots = [v]
        for _ in range(p[0]//2-1):
            v = self.add(v,role)
        for i in range(1,4):
            v = self.add(v,role)
            u = v
            for _ in range(p[i]//2):
                u = self.add(u,1-role)
            roots.append(u)
            for _ in range((h[i]-1)//2):
                v = self.add(v,role)
        return roots

    def profiles(self,blocks):
        roots = []
        for f,r in blocks:
            x,y=private(f,r)
            roots.append((self.side(f,x,0), self.side(r,y,1)))
        require(self.cursor==self.parts and max(self.degree)==3, "components or degree")
        touched = bytearray(len(self.degree))
        owned = bytearray(len(self.degree))
        profiles=[]
        B=0
        for block, pair in enumerate(roots):
            costs = []
            for direction,seeds in enumerate(pair):
                nxt=self.sides[direction]
                tag=2*block+direction+1
                counter=Counter()
                for j,v in enumerate(seeds):
                    require(nxt[v]>=0, "empty starting list")
                    while v != -1:
                        require(v>=self.parts and touched[v] in (0,tag), "meeting or connector")
                        touched[v]=tag
                        owned[v] |= 1<<j
                        B+=1+(nxt[v]>=0)
                        v=nxt[v]
                for i,t in enumerate(touched):
                    if t==tag:
                        counter[owned[i]]+=1+(nxt[i]>=0)
                costs.append([tuple(sum(n*min(k,(bits & mask).bit_count())
                                        for mask,n in counter.items()) for k in range(1,5))
                              for bits in range(16)])
            masks=[plus(costs[0][15^bits],costs[1][bits]) for bits in range(16)]
            require(masks==analytic_masks(*blocks[block]), "physical mask mismatch")
            profiles.append(masks)
        require(B==sum(row[0][-1]+row[15][-1] for row in profiles), "complete work")
        return profiles, B


def physical(target):
    # One extra demand imposes z0 <= z1. The two weights are 2 and 4.
    blocks,b,value=layout([2,4],target,1)
    tree=Tree(8)
    rows,B=tree.profiles(blocks)
    covers=0
    minima=[B]*4
    prices=((3,2),(1,1),(5,6))
    ties={w:[] for w in prices}
    for bits in product(range(16),repeat=4):
        if bits[0]&1 and not bits[1]&1:
            continue
        covers+=1
        c=plus(*(table[mask] for table,mask in zip(rows,bits)))
        minima=list(map(min,c,minima))
        for u,v in prices:
            charge=(u*c[0]+v*c[3])*value.denominator
            bound=(u*b[0]+v*b[3])*value.numerator
            require(charge>=bound, "price undercut")
            if charge==bound:
                ties[u,v].append((bits,c))
    exposed=ties[1,1]
    profiles=[]
    for w,choices in ties.items():
        # Same source signature on all minimizers iff the residual components agree.
        signatures={tuple(bits[i]>>k&1 for bits,c in choices)
                    for i in range(4) for k in range(4)}
        free=sorted(x for x in signatures if min(x)<max(x))
        count=0
        for sig in free:
            changes=set()
            for i,(_,a) in enumerate(choices):
                for j,(_,brow) in enumerate(choices):
                    if sig[i] or not sig[j] or any(x[i]!=x[j] for x in free if x!=sig):
                        continue
                    changes.add(minus(brow,a))
            require(len(changes)==1, "nonmodular or missing step")
            dx=changes.pop()
            count+=int(bool(dx[0] or dx[3]))
        expected=int(w!=(1,1))
        require(count==expected and len(free)==2+expected and len(choices)==3*(1+expected),
                "residual classes")
        profiles.append(dict(price=w,free=len(free),paid_changing=count,plans=len(choices)))
    require(tuple(minima)==b and covers==49152, "actual floors")
    require({bits for bits,c in exposed}=={(0,0,0,0),(0,15,0,0),(15,15,0,0)}, "hidden choices")
    optimal=[]
    for j in (1,2):
        best=min(max(Fraction(x,j*y) for x,y in zip(plus(*[c for bits,c in draws]),b))
                 for draws in product(exposed,repeat=j))
        if best==value:
            optimal.append(j)
    require(min(optimal)==(1 if target==4 else 2), "draw gap")
    return dict(target=target, vertices=len(tree.degree), deliveries=B, pairs=17, covers=covers,
                floors=b, residual_profiles=profiles, exposed=[c for _,c in exposed], value=str(value), minimum=min(optimal))


def sparse(weights,arcs,matching=4):
    slots=[[] for _ in weights]
    for i,j in arcs:
        slots[i].append(len(slots[i]))
        slots[j].append(len(slots[j]))
    copies=[]
    constraints=[]
    groups=[]
    for w,uses in zip(weights,slots):
        ids=list(range(len(copies),len(copies)+max(len(uses),1)))
        groups.append(ids)
        copies.extend([w]+[0]*(len(ids)-1))
        if len(ids)>1:
            constraints.extend(((i,0),(j,1)) for i,j in zip(ids,ids[1:]+ids[:1]))
    free=[iter(g) for g in groups]
    for i,j in arcs:
        constraints.append(((next(free[i]),2),(next(free[j]),2)))
    if len(copies)%2:
        copies.append(0)
    ends=[u for c in constraints for u in c]
    require(len(set(ends))==len(ends), "matching edge incident twice")
    successors=[{i} for i in range(len(copies))]
    for (i,_),(j,_) in constraints:
        successors[i].add(j)
    for k in range(len(copies)):
        for row in successors:
            if k in row:
                row.update(successors[k])
    expected=[{j} for j in range(len(weights))]
    for i,j in arcs:
        expected[i].add(j)
    for k in range(len(weights)):
        for row in expected:
            if k in row:
                row.update(expected[k])
    for j,g in enumerate(groups):
        require(set(g)=={i for i in successors[g[0]] if g[0] in successors[i]}, "copy cycle")
        require(expected[j]=={i for i,q in enumerate(groups) if q[0] in successors[g[0]]},
                "wrong projected order")
    return copies,matching*len(copies)+len(constraints)


def hardness():
    tested=set()
    counts=Counter()
    for v,p in ((4,3),(5,3),(5,4)):
        possible=list(combinations(range(v),2))
        for mask in range(1,1<<len(possible)):
            edges=[pair for i,pair in enumerate(possible) if mask>>i&1]
            clique=any(all(e in edges for e in combinations(g,2)) for g in combinations(range(v),p))
            b=max(len(edges),comb(p,2))+1
            t=b*p+comb(p,2)
            W=b*v+len(edges)
            P=6*W-2*t
            choices=set()
            for selected in range(1<<v):
                induced=sum(bool((selected>>i)&(selected>>j)&1) for i,j in edges)
                choices.update(b*selected.bit_count()+a for a in range(induced+1))
            inner={a+extra for a in choices for extra in (0,3*W-2*t,5*W-2*t)}
            require((P//2 in inner)==clique and min(inner)==0 and max(inner)==P, "half target")
            for D in (1,2,3,5):
                G=P+1+(1-(P+1+P//2))%D
                m=G+P//2
                require(gcd(m,D)==1 and G>P, "gate")
                legal=[0]+[G+x for x in sorted(inner)]
                # Exact attainable j-fold totals, packed as a bit array in an integer.
                bits=1
                hits=[]
                for j in range(1,2*D+1):
                    new=0
                    for a in legal:
                        new |= bits << a
                    bits=new
                    if j*m%D==0 and (bits>>(j*m//D))&1:
                        hits.append(j)
                require(hits==([D,2*D] if clique else [2*D]), "exact gap")
                counts["yes" if clique else "no"]+=1
                key=(v,p,len(edges),D)
                if key not in tested:
                    tested.add(key)
                    weights=[b]*v+[1]*len(edges)+[3*W-2*t,2*W,G]
                    arcs=[(v+i,j) for i,e in enumerate(edges) for j in e]
                    gate=len(weights)-1
                    arcs += [(gate-1,gate-2)]+[(i,gate) for i in range(gate)]
                    cp,pairs=sparse([2*D*a for a in weights],arcs)
                    blocks,floor,value=layout(cp,2*m,D)
                    require(pairs>=4*len(cp) and len(cp)<=sum(cp), "sizes")
                    for f,r in set(blocks):
                        analytic_masks(f,r)
                    counts["sparse_templates"]+=1
    return counts


if __name__=="__main__":
    print(json.dumps(dict(physical=[physical(t) for t in (2,4)], graphs=hardness()),
                     indent=2,sort_keys=True))
