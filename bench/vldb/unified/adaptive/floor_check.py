"""Independent storage-first selection over explicit physical counts."""
from collections import Counter
import hashlib
import struct

import coalesced_check as words
import occurrence_check as occurrences
import prefix_check
import turn_check
from panel import require

MODES={"o":"Literal","y":"KeepOwner","x":"MaxRepeats","z":"MinBytes"}


def maximum(groups):
    """Track all terminal letters, independently of the Rust exclusion."""
    prev={}
    for row in groups:
        top=max(prev.values(),default=0)
        start=[max(top,prev.get(x,-1)+1) for x in row]
        if len(row)==1:
            prev={row[0]:start[0]}
        else:
            first=max(range(len(row)),key=start.__getitem__)
            other=max(start[:first]+start[first+1:])
            prev={x:(other if i==first else start[first]) for i,x in enumerate(row)}
    return max(prev.values())


def best_body(groups,width):
    n=sum(map(len,groups))
    plain=words.words(n,width)
    bound=maximum(groups)
    literal_bytes=words.words(n-bound,width)
    compressed=literal_bytes+(n+6)//8
    tolerance=8*literal_bytes//width-(n-bound)
    return min(plain,compressed),bound,tolerance


def body(edges,target,width):
    labels={e[target] for e in edges}
    if len(labels)==len(edges) or width<=1:
        return words.words(len(edges),width)
    return best_body(turn_check.partition(edges,target)[2],width)[0]


class Bids:
    """Recompute local and projected offers from actual endpoint values."""

    inline=False

    def __init__(self,mode):
        self.mode=mode
        self.repriced=mode in ("MaxRepeats","MinBytes")
        self.owners=hashlib.sha256()

    def __call__(self,edges,ordinary):
        return occurrences.choice(edges,ordinary,body if self.repriced else None)

    def record(self,edges,ordinary,cost,target,counts):
        (old,prior),_,labels=occurrences.choice(edges,ordinary)
        held=old
        n=len(edges)
        if prior is not None and self.mode!="Literal":
            width=(max(labels[prior])-min(labels[prior])).bit_length()
            held+=body(edges,prior,width)-words.words(n,width)
        actual=cost if self.repriced else held
        require(actual<=held<=old,"higher price after extra options")
        if not self.repriced:
            require(prior==target and cost==old,"owner control changed")
        counts["held_gain"]+=old-held
        counts["offer_gain"]+=held-actual
        counts["new_owner_rows"]+=n*(prior!=target)
        counts["new_owner_parts"]+=int(prior!=target)
        counts["from_matrix"]+=n*(prior is None and target is not None)
        counts["from_carrier"]+=n*(prior is not None and prior!=target)
        counts["variable_cost"]+=actual
        counts["ordinary_cost"]+=old
        self.owners.update(struct.pack("<HB",n,0 if target is None else target+1))


def solve(groups,weights,width,fee,mode):
    """Enumerate all exact counts at minimum size. Never combine residues."""
    n=sum(map(len,groups))
    plain=words.words(n,width)
    require(fee==0,"lexicographic selection has no scalar fee")
    if mode=="Literal":
        return words.solve(groups,weights,width,0,"Joint")
    minimum,bound,tolerance=best_body(groups,width)
    if minimum==plain:
        return words.solve(groups,weights,width,0,"Joint")
    period=1 if mode=="MaxRepeats" else tolerance+1
    require(1<=period<=32,"infeasible packing period")
    table=words.all_counts(groups,weights)
    require(bound==max(e for e,_ in table),"independent maximum mismatch")
    def candidates():
        for (e,v),(work,native,path) in table.items():
            size=words.words(n-e,width)+(n+6)//8
            if size==minimum and (mode!="MaxRepeats" or e==bound):
                yield (work,native),v,e%period,path
    best,_,_,back=min(candidates())
    order=[prefix_check.arrange(len(group),u,v)
           for group,(v,u) in zip(groups,reversed(back),strict=True)]
    return best,order,True,min(bound+1,period)


class Forecast(words.Forecast):
    def __init__(self,samples,prices,mode):
        super().__init__(samples,(prices,0,mode))
        self.selector=Bids(mode)

    def arrange(self,predicate,edges,target,counts):
        part=words.Placed(predicate,edges,target,self.price,counts,solver=solve)
        return self.record(predicate,edges,target,part)

    def payload(self):
        return dict(super().payload(),owner_sha256=self.selector.owners.hexdigest())


FIELDS=("held_gain","offer_gain","new_owner_rows","new_owner_parts","from_matrix","from_carrier",
        "variable_cost","ordinary_cost")


def report(rec,header,build):
    event,=build["events"]
    policy=header["compression"]
    control=rec["layout"]=="repaired"
    expected=None if control or policy=="Literal" else policy
    require(event.get("compression")==expected and not event.get("run_mode"),"wrong floor policy")
    words.check(rec,build,header["prefix_prices"],0,control)
    require(rec["run_states"]<=32 and rec["run_peak"]<=32*(19*rec["k"]+72),"floor memory bound")
    p=build["positions"]
    rec.update(compression=policy,**{key:p.get(key,0) for key in FIELDS})
    require(rec["from_matrix"]+rec["from_carrier"]==rec["new_owner_rows"],"owner transitions")
    require(rec["ordinary_cost"]-rec["variable_cost"]==rec["held_gain"]+rec["offer_gain"],
            "saving decomposition")
    if not control:
        require(rec["variable_cost"]==p["gaps"]+26*p["parts"]+p["body"]+event["link_bytes"],
                "charged leaf price")
    if policy in ("Literal","KeepOwner"):
        require(not rec["new_owner_rows"] and not rec["offer_gain"] and
                rec["held_gain"]==rec["run_saved"],"changed control")

def measure(out,key,a,b):
    out["before_"+key]+=a
    out["after_"+key]+=b
    out["more_"+key]+=int(b>a)
    out["less_"+key]+=int(b<a)
    out["max_before_"+key]=max(out["max_before_"+key],a)
    out["max_after_"+key]=max(out["max_after_"+key],b)


def response(out,task,x,y,same_queue=True):
    full=task.startswith("scan")
    fixed=("window_reads","ranges","reopened","batch") if full else ("sample","kind")
    if same_queue:
        fixed+=("peak_pending_rows",)
    require(all(x[k]==y[k] for k in (*fixed,"order","hash","rows")),
            "different answer or window")
    out["requests"]+=1
    read="file_read_bytes" if full else "bytes"
    seeks="file_seeks" if full else "seeks"
    for key in (read,seeks,"axis_pages","axis_ids","axis_bytes","axis_rejected","local_read_bytes",
                "rank_reads","peak_rank_bytes","sorted","buffered","walk_intervals",
                "walk_prefix_intervals","walk_comparisons","walk_updates","walk_copies",
                "walk_literal_reads","walk_peak_control_bytes","walk_peak_cursor_bytes",
                "walk_packed_reads","walk_cache_reads","reorder_slots","reorder_reads"):
        measure(out,key,x.get(key,0),y.get(key,0))


def construction(out,before,after,left,right):
    a,b=before["positions"],after["positions"]
    x,=before["events"]
    y,=after["events"]
    require(all(x[k]==y[k] for k in ("replicas","scratch_bytes","windows","parts","rows")),
            "different decomposition")
    saved=before["length"]-after["length"]
    prev=left["compression"]
    policy=right["compression"]
    layout=before["layout"]
    if layout=="repaired":
        require(before["image_sha256"]==after["image_sha256"],"changed repair baseline")
    if prev=="MaxRepeats" or policy=="KeepOwner":
        require(before["walk"]["owner_sha256"]==after["walk"]["owner_sha256"],"changed owners")
    if prev=="MaxRepeats":
        require(saved==0 and
                all(x[k]==y[k] for k in ("framing","navigation","axis_bytes","axis_pages")) and
                b.get("priced_after",0)<=a.get("priced_after",0),"failed minimum-byte repricing")
    if layout=="occurrences":
        require(a["ordinary_cost"]==b["ordinary_cost"],"local opportunity set")
        require(saved==a["variable_cost"]-b["variable_cost"]>=0,"archive difference")
        if prev=="KeepOwner":
            require(saved==b["offer_gain"] and a["held_gain"]==b["held_gain"],"owner saving")
    if layout=="occurlate":
        require(saved>=0,"unconstrained portfolio grew")
    out["attempts"]+=1
    out["saved"]+=saved
    for name in ("length","rss"):
        measure(out,name,before[name],after[name])
    for k in ("payload","navigation","framing","axis_pages","axis_ids","axis_bytes"):
        measure(out,k,x[k],y[k])
    for k in (*FIELDS,"run_peak","run_states","run_work","run_evaluated","run_saved","run_linked",
              "run_copies","link_bytes","generated_slots","generated_literals","turn_parts",
              "expanded_parts","turn_moved","prefix_four","priced_before","priced_after",
              "activated","retired","rotated"):
        measure(out,k,a.get(k,0),b.get(k,0))


def compare(old,new):
    """Use only arms present on both sides, retaining strict-page losses."""
    baseline=iter(old)
    candidate=iter(new)
    left,right=next(baseline),next(candidate)
    require(all(left[k]==right[k] for k in ("format","caps","revision","binary","code","compiler",
                "machine","os","kernel","data","deadline","reserve_gib","prefix_prices")),
            "different storage experiments")
    modes=list(MODES.values())
    require(modes.index(left["compression"])<modes.index(right["compression"]),"reversed controls")
    common=[k for k in left["arms"] if k in right["arms"]]
    totals={arm:{key:Counter() for key in ("build","scan","peek","scan_physical","peek_physical")}
            for arm in common}
    def shared(items):
        return (r for r in items if r.get("layout") in common or "complete" in r)
    complete=False
    for before,after in zip(shared(baseline),shared(candidate),strict=True):
        require(not complete,"extra records")
        if "complete" in after:
            require(after["complete"] and before["complete"],"incomplete ledger")
            complete=True
            continue
        require(all(before[k]==after[k] for k in ("case","k","task","layout","order")),"packet")
        require(all(x["status"]==0 and not x["timeout"] and "error" not in x
                    for x in (before,after)),"failed trial")
        task=before["task"]
        out=totals[before["layout"]][task]
        if task=="build":
            construction(out,before,after,left,right)
            continue
        for x,y in zip(before["events"],after["events"],strict=True):
            response(out,task,x,y)
    require(complete,"missing receipt")
    for report in totals.values():
        size=len(left["data"])*len(left["caps"])
        require(report["build"]["attempts"]==size,"missing archive")
        for task,width in (("scan",6),("peek",120)):
            for side in ("","_physical"):
                require(report[task+side]["requests"]==size*width,"incomplete query packet")
    return totals
