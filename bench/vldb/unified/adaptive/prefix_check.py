"""Independent physical adjacency pricing.

The verifier compares every possible first/last pair. It does not
reuse the producer's prefix minima, suffix minima or admission cuts.
"""
from itertools import pairwise
from panel import require
import turn_check


def arrange(n,u,v):
    row=tuple(range(n))
    if u==0 and v==n-1:
        return row
    if u>v:
        return row[u:]+row[v+1:u]+row[:v+1]
    return (u,)+row[v+1:]+row[:u]+row[u+1:v+1]


def rotation_moves(n,u,v):
    """Restoring the temporary inverse, then writing the physical order."""
    if u==0 and v==n-1:
        return 0,0
    if u>v:
        return (n,n) if u==v+1 else (2*n-v-1,n+u)
    work=(n-v+u if u else 0)+(n-u-1 if v+1<n else 0)
    return work,work


def internal(n,u,v):
    """Extra native ranges and reverse runs inside this single list."""
    if u==0 and v==n-1:
        return 0,0
    if u>v:
        return (1,1) if u==v+1 else (2,2)
    return 1+int(u>0)+int(v+1<n),1


def optimize(groups,weights,cyclic_only=False):
    """Input weights are native scan, reverse scan, peer and carrier lookup."""
    a,b,d,c=weights
    path=[]
    previous=None
    old=None
    constant=0
    for row in groups:
        n=len(row)
        constant+=a+b+d+c*n
        incoming=[(0,0,0)]*n
        if old is not None:
            for u,y in enumerate(row):
                def arrivals():
                    for x,(score,heads,v) in zip(old,previous,strict=True):
                        contiguous=int(v+1==len(old) and u==0)
                        gain=a*contiguous+b*(x<=y)+c*(x==y)
                        yield score-gain,heads-contiguous,v
                incoming[u]=min(arrivals())
        layer=[]
        back=[]
        for v in range(n):
            best=None
            candidates=((v+1)%n,) if cyclic_only else range(n)
            for u in candidates:
                if u==v and n>1:
                    continue
                extra,splits=internal(n,u,v)
                cost,heads,prior=incoming[u]
                entry=(cost+(a+d)*extra+b*splits,heads+extra,u,prior)
                if best is None or entry<best:
                    best=entry
            cost,heads,u,prior=best
            layer.append((cost,heads,v))
            back.append((u,prior))
        previous=layer
        old=row
        path.append(back)
    cost,heads,v=min(previous)
    ordered=[]
    for back in reversed(path):
        u,last=back[v]
        ordered.append(arrange(len(back),u,v))
        v=last
    return (cost+constant,heads+len(groups)),list(reversed(ordered))


def metrics(arranged):
    reverse,native=turn_check.cost(arranged)
    peer=sum(1+sum(a[0]+1!=b[0] for a,b in pairwise(group)) for group in arranged)
    physical=(v for group in arranged for _,_,v in group)
    carrier=1+sum(x!=y for x,y in pairwise(physical))
    return native,reverse,peer,carrier


def objective(prices,values):
    return sum(p*v for p,v in zip(prices,values,strict=True))


FIELDS=("s_scan","o_scan","s_prefix","o_prefix")


class Prefix(turn_check.Arrangement):
    def __init__(self,predicate,edges,target,profile,counts):
        prices,cyclic_only=profile
        major=1-target
        indexes=(major,target,2+major,2+target)
        weights=tuple(prices[i] for i in indexes)
        original,ordinal,labels=turn_check.partition(edges,target)
        n=len(edges)
        best,orders=optimize(labels,weights,cyclic_only)
        positioned=[[row[i] for i in order] for row,order in zip(ordinal,orders,strict=True)]
        before,after=metrics(ordinal),metrics(positioned)
        old=objective(weights,before)
        new=objective(weights,after)
        require(best==(new,after[0]) and (new,after[0])<=(old,before[0]),"objective")
        for j,x,y in zip(indexes,before,after,strict=True):
            counts["before_"+FIELDS[j]]+=x
            counts["after_"+FIELDS[j]]+=y
        a,b,d,c=weights
        counts["priced_before"]+=old
        counts["priced_after"]+=new
        counts["prefix_considered"]+=1
        if n>=len(labels)>1 and b+2*c>3*a+d:
            counts["prefix_peak"]=max(counts["prefix_peak"],2*n+17*max(map(len,labels)))
            counts["prefix_planned"]+=1
        moved=0
        expanded=False
        for perm in orders:
            u,v=perm[0],perm[-1]
            reads,writes=rotation_moves(len(perm),u,v)
            moved+=reads
            counts["prefix_written"]+=writes
            if reads:
                counts["prefix_altered"]+=1
                if u!=v+1:
                    expanded=True
                    counts["prefix_three" if u>v else "prefix_split"]+=1
                    counts["prefix_four"]+=int(0<u<v<len(perm)-1)
        require(not moved or b+2*c>3*a+d,"unprofitable edit")
        require(not expanded or (not cyclic_only and c>2*a+d),"avoidable expansion")
        necessary=n>=6 and c>2*(a+d) and b+((n-2)//2)*(c-2*a-d)>a+d
        require(not any(0<p[0]<p[-1]<len(p)-1 for p in orders) or necessary,"avoidable fourth piece")
        super().__init__(predicate,target,original,positioned,moved,expanded)
        counts["turn_parts"]+=int(moved>0)
        counts["expanded_parts"]+=int(expanded)
        counts["turn_original"]+=before[1]
        counts["turn_reverse"]+=after[1]
        counts["turn_native"]+=after[0]
        counts["turn_saved"]+=before[1]-after[1]
        counts["turn_extra"]+=after[0]-1
        counts["turn_reorder_reads"]+=self.restore
        counts["turn_moved"]+=self.moved


class Forecast(turn_check.Forecast):
    def arrange(self,predicate,edges,target,counts):
        return Prefix(predicate,edges,target,self.price,counts)


def report(rec,header,build):
    event,=build["events"]
    p=build["positions"]
    profile=header["prefix_prices"]
    expected=profile if rec["layout"]!="repaired" else None
    require(event["prefix_prices"]==expected and not event["turn_price"],"wrong demand")
    require(event["cyclic_only"]==bool(expected and header["cyclic_only"]),"wrong candidate set")
    require((event["reorder_reads"],event["reorder_slots"])==
            (p.get("turn_reorder_reads",0),p.get("turn_moved",0)),"inverse work")
    before=[p.get("before_"+key,0) for key in FIELDS]
    after=[p.get("after_"+key,0) for key in FIELDS]
    for label,counts in (("before",before),("after",after)):
        require(objective(profile,counts)==p.get("priced_"+label,0),"workload price")
    for side,f in enumerate(build["walk"]["full"]):
        require((f.get("intervals",0),f.get("prefix_intervals",0))==
                (after[side],after[side+2]),"unaccounted ranges")
    require(rec["scan"]["intervals"]==3*sum(after[:2]),"full traversal")
    require(rec["scan"]["prefix_intervals"]==3*sum(after[2:]),"point traversal")
    require(rec["scan"]["slots"]==6*p.get("generated_slots",0),"coverage")
    require(p.get("prefix_considered",0)==p.get("generated_parts",0),"unpriced parts")
    require(p.get("prefix_peak",0)<=19*rec["k"],"planning space")
    rec.update(demand=profile,cyclic_only=header["cyclic_only"],before=before,after=after)
    for key in ("turn_parts","expanded_parts","turn_moved","turn_reorder_reads",
                "prefix_planned","prefix_altered","prefix_peak","prefix_three","prefix_split",
                "prefix_four","prefix_written","priced_before","priced_after"):
        rec[key]=p.get(key,0)


def compare(old,new):
    """Cross-price both placements on the observed interval vectors.
    The identity and execution comparisons precede this step.
    """
    from collections import Counter
    baseline=iter(old)
    candidate=iter(new)
    first,second=next(baseline),next(candidate)
    profile=second["prefix_prices"]
    require(first["format"]==second["format"],"placement grammar")
    totals=Counter()
    peak=0
    before=[0]*4
    after=[0]*4
    for left,right in zip(baseline,candidate,strict=True):
        if right.get("task")!="build":
            continue
        a,b=left["positions"],right["positions"]
        x=[a.get("after_"+k,0) for k in FIELDS]
        y=[b.get("after_"+k,0) for k in FIELDS]
        require(all(a.get("before_"+k,0)==b.get("before_"+k,0) for k in FIELDS),
                "different starting layout")
        old_cost=objective(profile,x)
        new_cost=objective(profile,y)
        require(new_cost<=old_cost,"priced regression")
        totals["attempts"]+=1
        totals["cheaper"]+=new_cost<old_cost
        totals["different"]+=x!=y
        for i,key in enumerate(FIELDS):
            before[i]+=x[i]
            after[i]+=y[i]
            totals["more_"+key]+=y[i]>x[i]
            totals["less_"+key]+=y[i]<x[i]
        for key in ("prefix_considered","prefix_planned","prefix_altered","prefix_written",
                    "prefix_three","prefix_split","prefix_four","expanded_parts"):
            totals[key]+=b.get(key,0)
        peak=max(peak,b.get("prefix_peak",0))
    return dict(prices=profile,peak=peak,before=before,after=after,
                cost_before=objective(profile,before),cost_after=objective(profile,after),**totals)
