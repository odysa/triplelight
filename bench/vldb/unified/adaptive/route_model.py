"""Independent overlay of endpoint membership on the physical layer trace."""
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter

import page_check

from block_model import bits
from panel import require


class AxisRoutes:
    def __init__(self):
        self.labels=set()
        self.work=Counter(vertices=0,slots=0,links=0,groups=0,retained=0,lookups=0,
                          probes=0,hits=0,ranks=0,emitted=0)

    def add(self,physical,opened):
        for k in bits(opened):
            if physical[k]:
                xs,ys,n,_,_=physical[k]
                self.labels.update(xs)
                self.labels.update(ys)
                self.work.update(slots=len(xs)+len(ys),retained=n,groups=1)
        self.work["vertices"]=len(self.labels)

    def execute(self,physical,selected,graph,frontier):
        for k in bits(selected):
            if physical[k]:
                xs,ys,_,_,_=physical[k]
                self.work.update(probes=len(xs)+len(ys),
                                 hits=len(xs&frontier[0])+len(ys&frontier[1]))
        for side,queries in enumerate(frontier):
            targets=set()
            for x in queries:
                targets.update(graph[side].get(x,()))
            self.work.update(lookups=len(queries),emitted=len(targets),
                             ranks=sum(len(graph[side].get(x,())) for x in queries))

    def result(self):
        return dict(self.work)


RATES={"route_light":12,"route_full":80,"route_strict":256}


def axis_price(axis,keys):
    """Compute minimum rank traffic after reserving a head and one link per probe."""
    lo,hi=min(axis),max(axis)
    n=len(axis)
    width=(hi-lo+1-n).bit_length()
    charge=13+8*((n*width+63)//64)
    a,b=bisect_left(keys,lo),bisect_right(keys,hi)
    if not width:
        return charge,10*(b-a)
    first=int(a<b and keys[a]==lo)
    return charge,18*first+(b-a-first)*(1+17*(n+1).bit_length())


class Decisions:
    def __init__(self,rate):
        self.rate=rate
        self.labels=set()
        self.promoted=set()
        self.work=Counter(vertices=0,slots=0,links=0,groups=0,retained=0,lookups=0,
                          probes=0,hits=0,ranks=0,emitted=0,considered=0,floor=0,setup=0,allowance=0)

    def visit(self,k,xs,ys,n,setup,floor):
        if k in self.promoted:
            return True
        self.work.update(considered=1)
        slots=len(xs)+len(ys)
        fee=slots*self.rate
        if floor<setup+fee:
            return False
        self.promoted.add(k)
        self.labels.update(xs,ys)
        self.work.update(slots=slots,retained=n,groups=1,links=slots,
                         floor=floor,setup=setup,allowance=fee)
        self.work["vertices"]=len(self.labels)
        return True


class PaidRoutes(AxisRoutes):
    """Recompute decisions from raw grouped rows, independently of compressed metadata."""
    def __init__(self,source,n,p,cap,mode):
        super().__init__()
        self.policies={name:Decisions(rate) for name,rate in RATES.items()}
        self.pending=[]
        self.groups={}
        with source.open("rb") as raw:
            for block in page_check.adaptive(raw,n,cap,mode,Counter()):
                count=len({q for _,q,_ in block})
                edges=array("Q",(v for s,q,o in block if q==p for v in (s,o)))
                self.pending.append((count,edges))

    def add(self,physical,opened):
        super().add(physical,opened)
        if self.pending:
            self.groups=dict(zip(sorted(physical),self.pending,strict=True))
            self.pending=[]

    def execute(self,physical,selected,graph,frontier):
        super().execute(physical,selected,graph,frontier)
        outputs={tag:(set(),set()) for tag in self.policies}
        keys=[sorted(side) for side in frontier]
        for k in bits(selected):
            if not physical[k]:
                continue
            xs,ys,n,_,_=physical[k]
            count,edges=self.groups[k]
            require(2*n==len(edges),"raw strip mismatch")
            c0,d0=axis_price(xs,keys[0])
            c1,d1=axis_price(ys,keys[1])
            admitted=[tag for tag,policy in self.policies.items()
                      if policy.visit(k,xs,ys,n,8*count+c0+c1,d0+d1)]
            if not admitted:
                continue
            hits=len(xs&frontier[0])+len(ys&frontier[1])
            targets=(set(),set())
            ranks=0
            raw=iter(edges)
            for x,y in zip(raw,raw,strict=True):
                if x in frontier[0]:
                    targets[0].add(y)
                    ranks+=1
                if y in frontier[1]:
                    targets[1].add(x)
                    ranks+=1
            for tag in admitted:
                for side in range(2):
                    outputs[tag][side].update(targets[side])
                self.policies[tag].work.update(hits=hits,probes=hits,ranks=ranks)
        for tag,policy in self.policies.items():
            policy.work.update(lookups=sum(map(len,keys)),emitted=sum(map(len,outputs[tag])))

    def result(self):
        return dict(super().result(),selective={tag:dict(policy.work)
                                                for tag,policy in self.policies.items()})


def verify(plan,cost,forecast):
    direct=forecast["label"]["routes"].copy()
    selective=direct.pop("selective",{})
    require(direct["hits"]<=direct["slots"]*cost["rounds"] and
            direct["vertices"]<=direct["slots"]<=2*direct["retained"] and
            direct["hits"]<=direct["probes"],"owner bounds")
    expected=direct.copy()
    if plan in RATES:
        expected=selective[plan]
        require(cost["floor"]>=cost["setup"]+cost["allowance"] and
                cost["allowance"]==RATES[plan]*cost["slots"],"unpaid registration")
        require(cost["slots"]<=direct["slots"] and cost["ranks"]<=direct["ranks"],"extra routes")
    elif plan=="route_local":
        expected={key:0 for key in direct}
    elif plan=="route_links":
        expected.update(probes=direct["hits"],links=direct["slots"])
    elif plan=="route_packed":
        expected.update(ranks=0)
    else:
        require(plan=="route_handles","unknown route")
    if selective and plan not in RATES:
        expected.update(considered=0,floor=0,setup=0,allowance=0)
    for k,v in expected.items():
        require(cost[k]==v,f"{plan} {k} {cost[k]} vs {v}")
