"""Finite checks of rooted rank-one hardness with only two cap functions."""

from array import array
from collections import Counter
from fractions import Fraction as Q
from itertools import combinations, product
from math import comb, gcd
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from hard import plus, minus, require, sparse


def vector(h):
    return (sum(h),sum(h)+h[1])


def assignment(hist,change,scale):
    step,rem=divmod(change[1],3)
    require(not rem and not step%2, "unbalanced deliveries")
    tail=hist[1]//2
    other=tail+(change[1]-change[0])//2
    outer=16*scale+2
    first=(outer,hist[0]-2*outer,outer)
    second=tuple(x+step+(tail-other)*factor for x,factor in zip(first,(1,2,1)))
    sides=((first,tail),(second,other))
    for lengths,cells in sides:
        require(cells>0 and cells%2 and min(lengths)>=2 and
                tuple(v%2 for v in lengths)==(0,1,0), "invalid paths")
    return sides


def maskcosts(sides):
    rows=[]
    for mask in range(8):
        u=e=0
        for (private,cells),bits in zip(sides,(mask^7,mask)):
            singles=sum(size for i,size in enumerate(private) if (1<<i)&bits)
            u+=singles
            e+=singles
            for owners in (3,6):
                u+=cells*bool(owners&bits)
                e+=cells*(owners&bits).bit_count()
        rows.append((u,e))
    require(all(row[0]>max(rows[0][0],rows[7][0]) and
                min(rows[0][1],rows[7][1])<=row[1]<=max(rows[0][1],rows[7][1])
                for row in rows[1:7]), "undominated mixture")
    return rows


def layout(weights,target):
    a=sum(weights)
    require(len(weights)%2==0 and len(weights)<=a and all(x%12==0 for x in weights),
            "inputs")
    require(target%12==0 and 0<target<a, "target")
    R=12*a
    b=(300*R,400*R)
    specs=[((16*x+7,8*x+2),(x,-x),False) for x in weights]
    left=(48*R+7,24*R+2)
    right=minus((202*R-3*target,101*R+2*target),plus(left,*(f for f,_,_ in specs)))
    specs.extend(((left,(-3*R+target,3*R),True),(right,(4*R,-4*R+a-target),True)))
    sides=[]
    tables=[]
    for h,delta,control in specs:
        pair=assignment(h,delta,R if control else 0)
        costs=maskcosts(pair)
        require(costs[0]==vector(h) and minus(costs[-1],costs[0])==delta, "whole sides")
        tables.append(costs)
        sides.append(pair)
    floors=plus(*(tuple(map(min,zip(*table))) for table in tables))
    price=sum(min(map(sum,table)) for table in tables)
    require(floors==b and Q(price,sum(b))==Q(101,100), "certificate")
    require(plus(*(table[0] for table in tables),(target,-target))==(303*R,404*R), "mean")
    return sides,tables,b


class Tree:
    def __init__(self):
        self.out=[array("i"),array("i")]
        self.more=[{},{}]
        self.degree=bytearray()

    def fresh(self,parent=None,rev=0):
        v=len(self.degree)
        for a in self.out:
            a.append(-1)
        self.degree.append(0)
        if parent is not None:
            require(0<=parent<v, "tree attachment")
            self.degree[v]+=1
            self.degree[parent]+=1
            for role,u,w in ((rev,parent,v),(1-rev,v,parent)):
                if self.out[role][u]<0:
                    self.out[role][u]=w
                else:
                    require(u not in self.more[role], "too many neighbors in role")
                    self.more[role][u]=w
        return v

    def chain(self,start,size,rev):
        for _ in range(size):
            start=self.fresh(start,rev)
        return start

    def component(self,connector,role,lengths,tail):
        a,b,c=lengths
        first=self.fresh(connector,role)
        x=self.chain(first,a//2,role)
        self.chain(x,(tail-1)//2,role)
        middle=self.fresh(x,1-role)
        y=self.fresh(middle,role)
        self.chain(y,(tail-1)//2,role)
        return first,self.chain(middle,(b-3)//2,1-role),self.chain(y,c//2,1-role)

    def inspect(self,sides):
        parts=2*len(sides)
        self.chain(self.fresh(),parts-1,0)
        roots=[[self.component(2*i+r,r,*side) for r,side in enumerate(pair)]
               for i,pair in enumerate(sides)]
        require(max(self.degree)==3, "undirected degree")
        seen=bytearray(len(self.degree))
        owners=bytearray(len(self.degree))
        work=0
        rows=[]
        for block,pair in enumerate(roots):
            hist=[]
            for role,seeds in enumerate(pair):
                tag=2*block+role+1
                primary=self.out[role]
                other=self.more[role]
                for index,root in enumerate(seeds):
                    require(primary[root]>=0, "empty starting list")
                    queue=[root]
                    for i in queue:
                        require(i>=parts and seen[i] in (0,tag), "intersection or connector")
                        seen[i]=tag
                        owners[i]|=1<<index
                        if primary[i]>=0:
                            queue.append(primary[i])
                        if i in other:
                            queue.append(other[i])
                    work+=2*len(queue)-1
                counter=Counter()
                for i,t in enumerate(seen):
                    if t==tag:
                        counter[owners[i]]+=1+(primary[i]>=0)+(i in other)
                require(max(k.bit_count() for k in counter)==2, "ownership")
                hist.append(counter)
            rows.append([tuple(sum(n*min(k,(mask&ids).bit_count())
                               for h,mask in zip(hist,(bits^7,bits)) for ids,n in h.items())
                               for k in (1,2)) for bits in range(8)])
        require(work==sum(row[0][-1]+row[-1][-1] for row in rows), "work")
        return rows,work


def physical(target):
    sides,tables,b=layout([12,24],target)
    tree=Tree()
    observed,work=tree.inspect(sides)
    require(tables==observed, "physical incidence")
    feasible=[plus(*(row[m] for row,m in zip(observed,bits)))
              for bits in product(range(8),repeat=4) if not (bits[0]&1) or bits[1]&1]
    require(tuple(map(min,zip(*feasible)))==b and len(feasible)==3072, "floor census")
    exposed=[row for row in feasible if sum(row)*100==101*sum(b)]
    require(len(exposed)==3, "price face")
    need=tuple(x*101//100 for x in b)
    minimum=1 if need in exposed else 2
    require(minimum==(1 if target==24 else 2) and
            any(plus(x,y)==plus(need,need) for x in exposed for y in exposed),"slots")
    return dict(target=target,vertices=len(tree.degree),deliveries=work,
                pairs=13,covers=len(feasible),minimum=minimum,floors=b,exposed=exposed)


def templates():
    count=0
    for n,k in ((4,3),(5,3),(5,4)):
        all_edges=list(combinations(range(n),2))
        for e in range(1,len(all_edges)+1):
            edges=all_edges[:e]
            b=max(e,comb(k,2))+1
            W=b*n+e
            t=b*k+comb(k,2)
            P=6*W-2*t
            for D in (1,2,3,5):
                G=P+1+(-P-P//2)%D
                m=G+P//2
                weights=[b]*n+[1]*e+[3*W-2*t,2*W,G]
                gate=len(weights)-1
                arcs=[(n+i,j) for i,pair in enumerate(edges) for j in pair]
                arcs.extend([(gate-1,gate-2)]+[(i,gate) for i in range(gate)])
                high=12*(2*D*m+1)
                w,pairs=sparse([12*D*x for x in weights]+[high],arcs,3)
                require(gcd(*w)==12 and high>2*D*(12*m) and pairs>=3*len(w),"period")
                layout(w,12*m)
                count+=1
    return count


if __name__=="__main__":
    print(json.dumps(dict(physical=[physical(t) for t in (12,24)],templates=templates()),
                     sort_keys=True,indent=2))
