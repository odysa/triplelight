"""Raw degree counters and an independent physical access calculation."""
from collections import Counter
from dataclasses import dataclass
import heapq

import page_check
import natural_check
from panel import require

MASK=(1<<64)-1
MODES=("rows","separate","once","overlap","infer")


def source(path):
    with path.open("rb") as file:
        while chunk:=file.read(4096*24):
            yield from page_check.TRIPLE.iter_unpack(chunk)


def word(h,x):
    z=h^x
    return (((z<<23)|(z>>41))*0x9e3779b97f4a7c15)&MASK


def answers(path):
    """Use the two most frequent predicates, breaking ties by numeric ID."""
    freq=Counter(p for _,p,_ in source(path))
    top=sorted(freq,key=lambda p:(-freq[p],p))[:2]
    counts={p:(Counter(),Counter()) for p in top}
    for s,p,o in source(path):
        if p in counts:
            counts[p][0][s]+=1
            counts[p][1][o]+=1
    p=top[0]
    for q in top:
        for bits in range(4):
            a=counts[p][bits&1]
            b=counts[q][bits>>1]
            h=joined=common=keys=0
            previous=None
            for x in heapq.merge(sorted(a),sorted(b)):
                if x==previous:
                    continue
                previous=x
                left,right=a[x],b[x]
                joined+=left*right
                common+=int(left>0 and right>0)
                keys+=1
                for value in (x,left,right):
                    h=word(h,value)
            yield dict(predicates=[p,q],bits=bits,rows=[freq[p],freq[q]],joined=joined,common=common,
                       keys=keys,hash=word(word(h,0),keys))


@dataclass
class Node:
    rows:int
    low:tuple
    high:tuple
    size:int
    children:tuple=()
    group:tuple|None=None
    side:int|None=None
    d:int=0
    profiles:tuple=()

    @classmethod
    def page(cls,children):
        lower=tuple(map(min,zip(*(d.low for d in children))))
        upper=tuple(map(max,zip(*(d.high for d in children))))
        return cls(sum(d.rows for d in children),lower,upper,8+56*len(children),tuple(children))

    def contains(self,p):
        return self.low[1]<=p<=self.high[1]

    def width(self,side):
        return self.high[side]-self.low[side]+1

    def direct(self,side):
        return (self.width(1)==1 and
                (self.width(side)==1 or self.rows==self.width(0)*self.width(2)))


class Tree:
    def __init__(self,profile=None):
        self.profile=profile
        self.leaves=[]
        self.profiles=()

    def capture(self,profiles):
        self.profiles=tuple(map(self.profile,profiles)) if self.profile else profiles

    def observe(self,rows,entry,group,axis,count):
        self.leaves.append(Node(rows,entry.low,entry.high,entry.length,
                                group=group,side=axis,d=count,profiles=self.profiles))
        self.profiles=()

    def levels(self):
        nodes=self.leaves
        require(len(nodes)>1,"requires parent directory")
        yield nodes
        while len(nodes)>1:
            nodes=[Node.page(nodes[i:i+64]) for i in range(0,len(nodes),64)]
            yield nodes

    def forecast(self,truth,k,natural=False):
        levels=list(self.levels())
        root=levels[-1][0]
        for sample in truth:
            p,q=sample["predicates"]
            bits=sample["bits"]
            legs=((p,2*(bits&1)),(q,2*(bits>>1)))
            depth=[overlap(level,legs) for level in levels]
            bound=2+2*k*depth[0]
            heads=2+2*(depth[0]+1)+128*sum(d+1 for d in depth[1:])
            axis=128*k*(depth[1]+1)
            usage=natural() if callable(natural) else natural_check.bill() if natural else None
            prices={m:estimate(root,legs,m,usage if m=="infer" else None) for m in MODES}
            result=dict(bound=bound,heads=heads,labels=axis,depth=depth,by_mode=prices)
            if natural:
                result["natural"]=dict(usage)
            yield result


def overlap(leaves,legs):
    events=Counter()
    for node in leaves:
        for p,side in legs:
            if node.contains(p) and node.width(side)>1:
                events[node.low[side]]+=1
                events[node.high[side]+1]-=1
    depth=peak=0
    for position in sorted(events):
        depth+=events[position]
        peak=max(depth,peak)
    return peak


def estimate(root,legs,mode,usage=None):
    """Simulate masks top down without reproducing the Rust scheduler."""
    bill=Counter(directory=28,images=0,leaves=0,axis_pages=0,axis_bytes=0,
                 axis_ids=0,descriptor_rows=0,owner_rows=0,seeks=1,separated=0,coalesced=0)

    def read(node,request):
        bill["seeks"]+=1
        if not node.children:
            bill["leaves"]+=1
            bill["images"]+=node.size
            if usage is not None:
                for profile in node.profiles:
                    profile.add(set(request),usage)
            return
        bill["directory"]+=node.size
        pages=set()
        for child in node.children:
            remaining=[leg for leg in request if child.contains(leg[0])]
            if mode=="infer":
                leaves=[leg for leg in remaining if not child.direct(leg[1])]
                bill["descriptor_rows"]+=child.rows*(len(remaining)-len(leaves))
                remaining=leaves
            if not remaining:
                continue
            owned=[leg for leg in remaining if leg[1]==child.side]
            if child.group and (mode=="rows" or owned):
                pages.add(child.group)
                if mode=="infer":
                    saturated=child.rows==child.d*child.width(2-child.side)
                    if saturated or child.rows==child.d:
                        known=remaining if saturated else owned
                        bill["owner_rows"]+=child.rows*len(known)
                        remaining=[leg for leg in remaining if leg not in known]
            if not remaining:
                continue
            if len(remaining)==2:
                common=max(child.low[i] for _,i in remaining)<=min(child.high[i] for _,i in remaining)
                if mode!="once" and not common:
                    bill["separated"]+=1
                    for one in remaining:
                        read(child,[one])
                    continue
                bill["coalesced"]+=1
            read(child,remaining)
        for _,n,ids in pages:
            bill["seeks"]+=1
            bill["axis_pages"]+=1
            bill["directory"]+=n
            bill["axis_bytes"]+=n
            bill["axis_ids"]+=ids

    if mode in ("rows","separate"):
        for leg in legs:
            read(root,[leg])
    else:
        read(root,legs)
    bill["bytes"]=bill["images"]+bill["directory"]
    return dict(bill)
