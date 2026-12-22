"""Replay run contractions using independently priced physical edge sequences."""
from collections import Counter
from dataclasses import dataclass
from itertools import groupby

import certify_check
from panel import require
import position_check
import private_check

ARMS=("inverse","events","segments","compact","funded")
FIELDS=("event_parts","selected_events","ignored_events","ordinary","contacts","emitted",
        "probes","groups","tables","cached","hits","table_reads","table_writes","peak_table")


def stretches(rows,side):
    """Partition one column, recording the opposing labels in each block."""
    return [[x[1-side] for x in run] for _,run in groupby(rows,lambda x:x[side])]


def offer(active,domain,bound):
    """First width with a free sentinel, then price the worst allowable miss rate."""
    if not active or active==(1<<64)-1 or domain>256:
        return None
    active//=active&-active
    width=next(w for w in range(1,9) if active<256**w-1)
    uncached=16*bound
    worst=16*domain+width*(bound+2*domain)
    return width,worst<=uncached


@dataclass
class Segment:
    carrier:int
    n:int
    keys:int
    domain:int
    minimum:int
    outgoing:list
    incoming:list

    @classmethod
    def of(cls,part):
        tgt=part.carrier//2
        outgoing=stretches(part.rows,1-tgt)
        incoming=stretches(part.rows,tgt)
        m,r=len(outgoing),len(incoming)
        require(m+r>=part.n+1 and m<=part.n and r<=part.n,"overlapping partition theorem")
        require(all(len(g)==len(set(g)) for g in outgoing+incoming),"duplicate neighbor")
        bound=part.literal_count if part.linked else part.n-m+1
        keys=len(set(part.events))
        domain=keys if part.ordinal else 1<<part.width
        require(bound<=r and keys<=min(r,domain),"class or run bound")
        return cls(tgt,part.n,keys,domain,bound,outgoing,incoming)

    def add(self,front,active,bill):
        bill["selected_events"]+=self.n
        for name,side,runs in (("owners",self.carrier,self.outgoing),
                               ("carriers",1-self.carrier,self.incoming)):
            bill[name]+=len(runs)
            for group in runs:
                sent=sum(x in front[side] for x in group)
                bill["contacts"]+=sent
                bill["emitted"]+=int(sent>0)
        option=offer(active[self.carrier],self.domain,self.minimum)
        if option:
            width,paid=option
            for arm in ("compact","funded") if paid else ("compact",):
                visits=len(self.incoming)
                bill[arm,"tables"]+=1
                bill[arm,"cached"]+=visits
                bill[arm,"hits"]+=visits-self.keys
                bill[arm,"table_reads"]+=visits*width
                bill[arm,"table_writes"]+=(self.keys+self.domain)*width
                bill[arm,"peak_table"]=max(bill[arm,"peak_table"],self.domain*width)


def audit(source,image,n,k,p,prices,recognize=None):
    """Check the plain archive and each occurrence placement against raw SPO."""
    checker=private_check.Forecast([],prices,"PrivateBoth")
    index={}
    def record(profiles):
        *events,local=profiles
        require(isinstance(local,private_check.Leaf),"missing inline cost")
        match=None
        ignored=0
        for part in events:
            if part.p==p:
                require(match is None,"repeated selected predicate")
                match=Segment.of(part)
            else:
                ignored+=part.n
        index[len(index)*k]=len(events),ignored,match
    ledger,_,totals=position_check.audit(source,image,n,k,position_check.DIRECT,[],
                                         capture=record,arrange=checker.arrange,selector=checker.selector,
                                         recognize=recognize)
    require(len(index)==(n+k-1)//k,"incomplete partition")
    return index,dict(rebuilt=ledger["restored_sha256"],parts=totals["parts"],rows=totals["rows"],
                      slots=totals.get("generated_slots",0),pieces=totals.get("generated_parts",0))


def costs(bill,arm,baseline):
    record={f:bill[f] for f in FIELDS}
    record["ordinary"]=baseline-bill["contacts"]
    require(record["ordinary"]>=0,"too many event contacts")
    if arm=="events":
        record["groups"]=[bill["selected_events"]]*2
        record["emitted"]=bill["contacts"]
    else:
        record["groups"]=[bill["owners"],bill["carriers"]]
    for field in FIELDS[-6:]:
        record[field]=bill[arm,field]
    record["probes"]=sum(record["groups"])-record["hits"]
    record["decoded"]=record["ordinary"]+bill["selected_events"]
    return record


def forecast(source,tree,k,request,layout,plans,index,observe=None):
    bills={method:Counter() for method in plans}
    def charge(mode,rounds,front,opens):
        if observe:
            observe(mode,front,opens)
        active=[sum(1<<pair[d] for pair in rounds["selected"]) for d in range(2)]
        bill=bills[mode]
        for leaf in opens:
            parts,ignored,events=index[leaf]
            bill["event_parts"]+=parts
            bill["ignored_events"]+=ignored
            if events is not None:
                events.add(front,active,bill)

    prediction=certify_check.compare(source,tree,k,request,layout,plans,charge)
    for name,steps in prediction["methods"].items():
        count=steps["summary"]["decoded"]
        steps["transfer"]={arm:costs(bills[name],arm,count) for arm in ARMS[1:]}
    return prediction
