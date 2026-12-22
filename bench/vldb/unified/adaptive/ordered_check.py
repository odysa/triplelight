"""Predict clipped direct streams from raw edges, including crossing reads."""
from collections import Counter, defaultdict
from itertools import groupby, permutations

import natural_check
import route_check
import scale_panel
from panel import require

ORDERS=tuple(permutations(range(3)))
KEYS=("parts","slots","runs","chosen","intervals","trees","native","reverse",
      "refills","comparisons","updates","packed_reads","cache_reads",
      "cursor_bytes","peak_cursor_bytes")
PEAKS=("peak_parts_bytes","peak_stream_bytes","peak_control_bytes")


def lead(rank):
    return next(i for i in ORDERS[rank] if i!=1)


def account(bill,part,first,selected=None):
    """Part has already been priced against the exact physical body.
    selected is a list of nonempty intervals from the raw endpoints.
    Each event holds its local displacement and absolute slot number.
    """
    n=part.n
    bill["parts"]+=1
    bill["slots"]+=n
    bill["runs"]+=part.runs
    linked=getattr(part,"linked",False)
    mask=(n+6)//8 if linked else 0
    bill["cursor_bytes"]+=mask
    bill["packed_reads"]+=13+part.words+2*mask
    ordinal=getattr(part,"ordinal",False)
    if ordinal:
        bill["packed_reads"]+=8*part.literal_count
    copies=literal_reads=0
    if selected is None:
        m,r=part.n,part.runs
        refill_cost=part.refills
    else:
        chains,width=selected
        if not chains:
            return
        m=sum(map(len,chains))
        r=len(chains)
        positions=(i for chain in chains for _,i in chain[1:])
        if linked:
            refill_cost=m-r
            for i in positions:
                j=part.literal[i]
                if j==part.literal[i-1]:
                    copies+=1
                else:
                    literal_reads+=1
                    refill_cost+=9+8*int((j*width)%64+width>64)
            bill["copies"]+=copies
            bill["literal_reads"]+=literal_reads
        else:
            refill_cost=sum(9+8*int((i*width)%64+width>64) for i in positions)
    reverse=part.carrier==first
    bill["intervals"]+=r
    bill["chosen"]+=m
    bill["trees"]+=int(reverse)
    bill["reverse" if reverse else "native"]+=m
    bill["refills"]+=m-r
    bill["packed_reads"]+=refill_cost
    if ordinal:
        bill["packed_reads"]+=8*(m-r-copies)
    updates=duels=0
    if reverse:
        if selected is None:
            updates,duels=part.matches,part.duels
        else:
            groups=[[v for v,_ in chain] for chain in chains]
            if linked:
                groups=[[key for key,_ in groupby(group)] for group in groups]
            updates,duels=natural_check.tournament(groups)
        bill["updates"]+=updates
        bill["comparisons"]+=duels
    bill["cache_reads"]+=(11 if reverse else 9)*m+m-r+literal_reads+4*updates+16*duels
    bill["ordered"]+=(m-copies)*int(reverse and r>1)
    bill["held"]+=m+(2*r-1 if reverse else 0)
    bill["cursor_bytes"]+=16*max(4,1<<(r-1).bit_length())+(4*r if reverse else 0)+(n+7)//8


def clip(part,edges,axis,labels,fixed,lower):
    """Check global IDs in source order. Form groups without converting
    query bounds to local ranks. Keep the physical width for pricing.
    """
    side=part.carrier//2
    rows=sorted(edges,key=lambda e:(e[1-side],e[side]))
    ids=[e[side] for e in rows]
    width=(max(ids)-min(ids)).bit_length()
    chosen=[]
    for i,(s,o) in enumerate(rows):
        if i==0 or ids[i]<ids[i-1]:
            chosen.append([])
        row=(labels[s] if axis==0 else s,part.p,labels[o] if axis==2 else o)
        if all(row[k]==x for k,x in fixed) and (not lower or row[lower[0]]>=lower[1]):
            interval=chosen[-1]
            require(not interval or interval[-1][1]+1==i,"noncontiguous match")
            interval.append((ids[i],i))
    require(len(chosen)==part.runs,"run count changed")
    return [c for c in chosen if c],width


def add(total,bill):
    total.update(bill)
    total["peak_cursor_bytes"]=max(total["peak_cursor_bytes"],bill["cursor_bytes"])


class Forecast:
    """Keep only counters. Each raw part is consumed with its own leaf."""
    def __init__(self,samples,mode=None):
        self.mode=mode
        self.full={i:Counter() for i in (0,2)}
        self.peek=[]
        self.requests=defaultdict(list)
        for rank,order in enumerate(ORDERS):
            for s,p,o,miss in samples:
                for kind in scale_panel.KINDS:
                    row=(s,p,miss if kind=="miss" else o)
                    n={"seek":1,"pair":2}.get(kind,3)
                    fixed=tuple(sorted((i,row[i]) for i in order[:n]))
                    lower=(order[1],row[order[1]]) if kind=="seek" else None
                    key=(fixed,lower,lead(rank))
                    self.requests[key].append(len(self.peek))
                    self.peek.append(Counter())

    def project(self,bill,part,first,edges,selected=None):
        if self.mode and part.carrier==first:
            route_check.account(bill,part,edges,selected,self.mode)
        else:
            before=bill["refills"]
            account(bill,part,first,selected)
            if self.mode:
                bill["steps"]+=bill["refills"]-before

    def capture(self,profiles,entry,edges,labels,axis):
        for first,total in self.full.items():
            bill=Counter()
            for part in profiles:
                self.project(bill,part,first,edges[part.p])
            (route_check.combine if self.mode else add)(total,bill)
        for (fixed,lower,first),indices in self.requests.items():
            if lower and entry.high[lower[0]]<lower[1]:
                continue
            if not all(entry.low[k]<=x<=entry.high[k] and (axis!=k or x in labels)
                       for k,x in fixed):
                continue
            bill=Counter()
            for part in profiles:
                selected=clip(part,edges[part.p],axis,labels,fixed,lower)
                self.project(bill,part,first,edges[part.p],selected)
            for i in indices:
                (route_check.combine if self.mode else add)(self.peek[i],bill)

    def payload(self):
        return dict(full=[self.full[i] for i in (0,2)],peek=self.peek)


class Family:
    def __init__(self,samples,modes=route_check.MODES):
        self.plans={"direct":Forecast(samples),**{k:Forecast(samples,k) for k in modes}}

    def capture(self,*args):
        for forecast in self.plans.values():
            forecast.capture(*args)

    def payload(self):
        return {k:p.payload() for k,p in self.plans.items()}


def check(actual,reference,plan,full,routed=False,physical=False):
    early=actual.get("kind")=="seek"
    if full:
        fields=("file_bytes","file_read_bytes","file_reads","file_seeks","window_reads","window_bytes",
                "parts_opened","upper_bytes","directory_calls","directory_bytes","ranges","reopened",
                "repeat_bytes","pushes","staged","direct","batch")
    else:
        fields=("sample","kind","bytes","reads","seeks","leaves","images","directory")
    for key in (*fields,"order","hash","rows","axis_pages","axis_ids","axis_bytes","axis_rejected",
                "peak_axis_bytes","peak_pending_rows","peak_heads","peak_queue_bytes"):
        require(actual[key]==reference[key],"changed output or physical schedule: "+key)
    for field in ("generated_parts","generated_slots","representatives","rank_planes","rank_reads","peak_rank_bytes"):
        require(actual[field]==0,"retained inverse: "+field)
    for field in ("expanded_slots","generated_literals","link_bytes"):
        require(not actual.get(field,0),"retained linked inverse: "+field)
    if physical:
        for name in ("reorder_slots","reorder_reads"):
            bound=plan.get(name,0)
            require(actual[name]==0 and (reference[name]<=bound if early else reference[name]==bound),
                    "inverse normalization "+name)
    metrics=KEYS+route_check.FIELDS if routed else KEYS
    if "walk_private_fields" in actual:
        private=("private_fields","private_bytes","private_ids","private_literals","private_keys")
        metrics+=private
        for name in private:
            require(actual[name]==0 and actual["walk_"+name]==reference[name],"inline opening "+name)
    if "walk_copies" in actual:
        metrics+=("copies","literal_reads")
    t={k:actual["walk_"+k] for k in (*metrics,*PEAKS)}
    for name in metrics:
        bound=plan.get(name,0)
        require((t[name]<=bound if early else t[name]==bound),
                f"direct {name} actual {t[name]} predicted {bound} order {actual['order']}")
    require(t["slots"]==reference["generated_slots"] and t["parts"]==reference["generated_parts"],
            "different occurrence population")
    consumed=t["native"]+t["reverse"]
    require(t["refills"]<=consumed<=t["chosen"]<=t["slots"] and
            t["intervals"]<=(t["chosen"] if physical else t["runs"]) and
            t["runs"]<=t["slots"] and t["comparisons"]<=t["updates"],"iteration bounds")
    if physical:
        if "walk_prefix_intervals" in actual:
            points=plan.get("prefix_intervals",0)
            seen=actual["walk_prefix_intervals"]
            require(seen<=points if early else seen==points,"prefix ranges")
        total=plan.get("turn_native",0)+plan.get("turn_reverse",0)
        require(t["intervals"]<=total if early else t["intervals"]==total,"physical heads")
    controls=t["refills"]
    if routed:
        require(t["followed"]<=t["jumps"] and t["steps"]>=t["refills"]
                and t["span"]<=2*t["slots"],"jump bounds")
        require(early or t["followed"]==t["jumps"],"unfollowed skip")
        controls=t["steps"]+t["jump_reads"]+t["table_reads"]
    require(t.get("copies",0)+t.get("literal_reads",0)<=t["refills"],"excess linked updates")
    controls+=t.get("literal_reads",0)
    require(t["cache_reads"]==9*consumed+2*t["reverse"]+controls+4*t["updates"]+16*t["comparisons"]
            and actual["local_read_bytes"]>=t["cache_reads"]+t["packed_reads"],"unreported read work")
    require(max(t["peak_cursor_bytes"],t["peak_stream_bytes"],t["peak_parts_bytes"])<=t["peak_control_bytes"]
            <=t["peak_cursor_bytes"]+t["peak_stream_bytes"]+t["peak_parts_bytes"],"control storage bounds")
    if not early:
        require(consumed==t["chosen"]==t["refills"]+t["intervals"]
                and actual["decoded"]==actual["rows"],"coverage")
    else:
        require(actual["rows"]<=actual["decoded"]<=reference["decoded"],"early emission")
    if full:
        c=reference.get("generated_literals",t["slots"])-reference.get("private_literals",0)
        n=t["slots"]+2*c+reference.get("expanded_slots",0)
        require(actual["sorted"]+c==reference["sorted"]+plan.get("ordered",0),"hidden sort")
        n-=reference.get("private_keys",0)
        require(actual["buffered"]+n+reference["representatives"]+reference.get("reorder_slots",0)==
                reference["buffered"]+plan.get("held",0),"hidden buffer")


class Pair:
    def __init__(self,forecast,routed=False,physical=False):
        self.physical=physical
        self.routed=routed
        self.forecast=forecast
        self.scans=[]

    def scan(self,rank,event,old):
        require(len(self.scans)==rank,"unpaired full scan")
        check(event,old,self.forecast["full"][lead(rank)//2],True,self.routed,self.physical)
        self.scans.append((event,old))

    def finish(self,probes,old):
        require(len(self.scans)==6,"missing scan")
        pairs=[]
        for event,control,plan in zip(probes,old,self.forecast["peek"],strict=True):
            check(event,control,plan,False,self.routed,self.physical)
            pairs.append((event,control))
        return dict(scan=reduce(self.scans,self.routed),peek=reduce(pairs,self.routed))


def reduce(pairs,routed=False):
    result=dict(queries=len(pairs),higher_read_bytes=sum(
        a["local_read_bytes"]>b["local_read_bytes"] for a,b in pairs))
    for key in ("local_read_bytes","buffered","sorted","decoded","ns","rank_reads"):
        for index,name in enumerate(("after","before")):
            result[name+"_"+key]=sum(p[index][key] for p in pairs)
    metrics=KEYS+route_check.FIELDS if routed else KEYS
    if "walk_copies" in pairs[0][0]:
        metrics+=("copies","literal_reads")
    for key in (*metrics,*PEAKS):
        collect=max if key.startswith("peak_") else sum
        result[key]=collect(a["walk_"+key] for a,_ in pairs)
    if "walk_prefix_intervals" in pairs[0][0]:
        result["prefix_intervals"]=sum(a["walk_prefix_intervals"] for a,_ in pairs)
    result["peak_rank_bytes"]=max(b["peak_rank_bytes"] for _,b in pairs)
    return result
