"""Exact whole-word cost from all attainable repeat counts.

The Rust producer merges states modulo the word period and updates
ordered minima. This oracle retains full repeat counts and paths.
"""
from collections import Counter
from itertools import pairwise
from math import gcd

from panel import require
import prefix_check
import turn_check

MODES={"r":"Joint","p":"AfterPlacement","u":"Unpacked"}


def words(n,w):
    return 8*((n*w+63)//64)


def all_counts(groups,weights):
    """Keep every reachable (repeat count, terminal letter) pair.

    A tie prefers smaller native cost, last position, first position
    and then smaller preceding last position, recursively.
    """
    a,b,d,c=weights
    previous={(0,0):(0,0,())}
    old=None
    for row in groups:
        incoming={}
        m=len(row)
        for (e,k),(work,h,path) in previous.items():
            for u,x in enumerate(row):
                if old is None:
                    key=(0,u)
                    entry=(0,0,())
                else:
                    contiguous=int(k+1==len(old) and u==0)
                    gain=a*contiguous+b*(old[k]<=x)+c*(old[k]==x)
                    key=e+(old[k]==x),u
                    entry=work-gain,h-contiguous,path
                if key not in incoming or entry<incoming[key]:
                    incoming[key]=entry
        new={}
        for (e,u),(work,h,path) in incoming.items():
            for v in range(m):
                if u==v and m>1:
                    continue
                extra,reverse=prefix_check.internal(m,u,v)
                cost=work+(1+extra)*(a+d)+(1+reverse)*b+m*c
                entry=cost,h+1+extra,((v,u),)+path
                key=e,v
                if key not in new or entry<new[key]:
                    new[key]=entry
        previous,old=new,row
    return previous


def preflight(groups,width):
    n=sum(map(len,groups))
    distinct=len({x for row in groups for x in row})
    adjacent=sum(bool(set(a).intersection(b)) for a,b in pairwise(groups))
    upper=min(n-distinct,adjacent)
    mask=(n+6)//8
    return (0 if words(n-upper,width)+mask>=words(n,width)
            else min(upper+1,64//gcd(64,width)))


def solve(groups,weights,width,fee,mode):
    """Return score, placement, whether linked and the DP state bound."""
    n=sum(map(len,groups))
    mask=(n+6)//8
    ordinary=words(n,width)
    (cost,h),plain=prefix_check.optimize(groups,weights)
    baseline=(cost+fee*ordinary,h)
    if mode=="AfterPlacement":
        e=sum(x==y for x,y in pairwise(groups[i][j] for i,row in enumerate(plain) for j in row))
        linked=words(n-e,width)+mask
        if fee and linked<ordinary:
            return (cost+fee*linked,h),plain,True,0
        return baseline,plain,False,0
    states=preflight(groups,width) if fee else 0
    if not states:
        return baseline,plain,False,0
    period=64//gcd(width,64)
    table=all_counts(groups,weights)
    def candidates():
        for (e,v),(work,native,path) in table.items():
            size=words(n-e,width)+mask
            yield (work+fee*size,native),v,e%period,path,size
    best,_,_,back,size=min(candidates())
    if best>=baseline:
        return baseline,plain,False,states
    require(size<ordinary,"unprofitable candidate")
    order=[prefix_check.arrange(len(row),u,v)
           for row,(v,u) in zip(groups,reversed(back),strict=True)]
    if mode=="Unpacked":
        best=(best[0]+fee*(ordinary-size),best[1])
    return best,order,mode=="Joint",states


class Placed(turn_check.Arrangement):
    def __init__(self,predicate,edges,target,profile,counts,solver=solve,ranked=False):
        prices,fee,mode=profile
        primary=1-target
        indexes=(primary,target,2+primary,2+target)
        weights=tuple(prices[i] for i in indexes)
        original,ordinal,labels=turn_check.partition(edges,target)
        width=(max(x[target] for x in edges)-min(x[target] for x in edges)).bit_length()
        if ranked:
            width=(len({x[target] for x in edges})-1).bit_length()
        best,orders,self.linked,states=solver(labels,weights,width,fee,mode)
        placed=[[row[i] for i in order] for row,order in zip(ordinal,orders,strict=True)]
        before,after=prefix_check.metrics(ordinal),prefix_check.metrics(placed)
        n=len(edges)
        ordinary=words(n,width)
        c=after[3] if self.linked else n
        mask=(n+6)//8 if self.linked else 0
        size=mask+words(c,width)
        old=prefix_check.objective(weights,before)+fee*ordinary
        new=prefix_check.objective(weights,after)+fee*size
        require((new,after[0])==best,"rounded objective")
        if solver is solve:
            require((new,after[0])<=(old,before[0]) or mode=="Unpacked","unpaid change")
        for j,x,y in zip(indexes,before,after,strict=True):
            counts["before_"+prefix_check.FIELDS[j]]+=x
            counts["after_"+prefix_check.FIELDS[j]]+=y
        moved=0
        expanded=False
        for perm in orders:
            u,v=perm[0],perm[-1]
            reads,writes=prefix_check.rotation_moves(len(perm),u,v)
            moved+=reads
            counts["prefix_written"]+=writes
            if reads:
                counts["prefix_altered"]+=1
                if u!=v+1:
                    expanded=True
                    counts["prefix_three" if u>v else "prefix_split"]+=1
                    counts["prefix_four"]+=int(0<u<v<len(perm)-1)
        super().__init__(predicate,target,original,placed,moved,expanded)
        self.words=words(c,width)
        self.ordinal=ranked
        self.literal_count=c
        self.width=width
        if self.linked:
            self.literal=[0]
            for x,y in pairwise(self.events):
                self.literal.append(self.literal[-1]+(x!=y))
            require(self.literal[-1]==c-1,"repeat count")
        a,b,d,lookup=weights
        regular=bool(len(labels)>1 and b+2*lookup>3*a+d)
        width_peak=max(map(len,labels))
        # Requested array bytes on a 64-bit target, including three
        # Vec headers in every state. Allocator rounding is excluded.
        storage=2*n+17*width_peak
        copy=n if solver is solve else 0
        workspace=copy+states*(storage+72) if states else (storage if regular else 0)
        counts["run_peak"]=max(counts["run_peak"],workspace)
        counts["run_states"]=max(counts["run_states"],states)
        counts["run_work"]+=n*states
        counts["run_evaluated"]+=int(states>0)
        counts["run_linked"]+=int(self.linked)
        counts["run_ordinary"]+=ordinary
        counts["run_body"]+=size
        counts["run_saved"]+=ordinary-size
        counts["run_copies"]+=n-c
        counts["turn_parts"]+=int(moved>0)
        counts["expanded_parts"]+=int(expanded)
        counts["turn_original"]+=before[1]
        counts["turn_reverse"]+=after[1]
        counts["turn_native"]+=after[0]
        counts["turn_reorder_reads"]+=self.restore
        counts["turn_moved"]+=self.moved
        counts["priced_before"]+=old
        counts["priced_after"]+=new


class Forecast(turn_check.Forecast):
    def __init__(self,samples,price):
        import hashlib
        super().__init__(samples,price)
        self.digest=hashlib.sha256()

    def arrange(self,predicate,edges,target,counts):
        return self.record(predicate,edges,target,Placed(predicate,edges,target,self.price,counts))

    def record(self,predicate,edges,target,part):
        import struct
        self.digest.update(struct.pack("<QBQ",predicate,target,len(edges)))
        for s,o in part.rows:
            self.digest.update(struct.pack("<QQ",s,o))
        return part

    def payload(self):
        return dict(super().payload(),placement_sha256=self.digest.hexdigest())


def report(rec,header,build):
    event,=build["events"]
    control=rec["layout"]=="repaired"
    mode=header["run_mode"]
    fee=header["run_fee"]
    profile=header["prefix_prices"]
    require(event.get("run_fee")== (None if control else fee),"wrong fee")
    require(event.get("run_mode")== (None if control else mode),"wrong run policy")
    check(rec,build,profile,fee,control)
    rec.update(run_fee=fee,run_mode=mode)


def check(rec,build,profile,fee,control):
    event,=build["events"]
    p=build["positions"]
    require(event["prefix_prices"]==(None if control else profile),"wrong prefix prices")
    require(not event["turn_price"] and not event["cyclic_only"],"wrong order policy")
    require((event["reorder_reads"],event["reorder_slots"])==
            (p.get("turn_reorder_reads",0),p.get("turn_moved",0)),"inverse work")
    before=[p.get("before_"+key,0) for key in prefix_check.FIELDS]
    after=[p.get("after_"+key,0) for key in prefix_check.FIELDS]
    for name,counts,size in (("before",before,"run_ordinary"),("after",after,"run_body")):
        cost=prefix_check.objective(profile,counts)+fee*p.get(size,0)
        require(cost==p.get("priced_"+name,0),"rounded price")
    for side,f in enumerate(build["walk"]["full"]):
        require((f.get("intervals",0),f.get("prefix_intervals",0))==
                (after[side],after[side+2]),"unaccounted ranges")
    require(rec["scan"]["intervals"]==3*sum(after[:2]),"full traversal")
    require(rec["scan"]["prefix_intervals"]==3*sum(after[2:]),"point traversal")
    require(rec["scan"]["slots"]==6*p.get("generated_slots",0),"coverage")
    require(p.get("run_copies",0)==event["generated_slots"]-event["generated_literals"],"literal count")
    require(p.get("run_body",0)==p.get("event_bytes",0)+event["link_bytes"],"mask accounting")
    require(p.get("run_peak",0)<=rec["k"]+64*(19*rec["k"]+72),"planning space")
    require(p.get("run_states",0)<=64,"state bound")
    rec.update(demand=profile,before=before,after=after)
    for key in ("turn_parts","expanded_parts","turn_moved","turn_reorder_reads","run_ordinary",
                "run_states","run_peak","run_work","run_linked","run_copies","run_saved",
                "run_body","run_evaluated","generated_literals","expanded_slots","link_bytes",
                "prefix_altered","prefix_written","prefix_four","priced_before","priced_after"):
        rec[key]=p.get(key,0)


def compare(old,new):
    """Joint placement against zero byte price or either one-step ablation."""
    baseline=iter(old)
    candidate=iter(new)
    left,right=next(baseline),next(candidate)
    require(all(left[k]==right[k] for k in ("format","arms","caps","revision","binary","code",
        "compiler","machine","os","kernel","data","deadline","reserve_gib","prefix_prices")),
        "different run experiments")
    fee=right["run_fee"]
    control=left["run_mode"]
    paired=(control in ("AfterPlacement","Unpacked") and left["run_fee"]==fee)
    require(right["run_mode"]=="Joint" and fee>0 and
            (paired or (control=="Joint" and not left["run_fee"])),"wrong run controls")
    totals={task:Counter() for task in ("build","scan","peek","scan_physical","peek_physical")}
    complete=False
    for before,after in zip(baseline,candidate,strict=True):
        require(not complete,"extra records")
        if "complete" in after:
            require(after["complete"] and before["complete"],"incomplete ledger")
            complete=True
            continue
        require(all(before[k]==after[k] for k in ("case","k","task","layout","order")),"packet")
        require(all(x["status"]==0 and not x["timeout"] and "error" not in x
                    for x in (before,after)),"failed trial")
        task=before["task"]
        if task=="truth":
            continue
        out=totals[task]
        if task=="build":
            a,b=before["positions"],after["positions"]
            x,=before["events"]
            y,=after["events"]
            require(all(x[k]==y[k] for k in ("framing","replicas","scratch_bytes","axis_bytes",
                "directory_bytes","generated_parts","generated_slots","representatives",
                "rank_planes","windows","parts")),"uncontrolled layout change")
            require(all(a.get(k,0)==b.get(k,0) for k in ("body","carrier_s","carrier_o",
                        "run_ordinary","turn_original")),"different ownership")
            saved=b.get("run_saved",0)-a.get("run_saved",0)
            require(before["length"]-after["length"]==saved>=0,"archive byte difference")
            old_cost=a.get("priced_after",0)+(fee-left["run_fee"])*a.get("run_body",0)
            new_cost=b.get("priced_after",0)
            require(new_cost<=old_cost,"worse exact rounded cost")
            same=before["walk"]["placement_sha256"]==after["walk"]["placement_sha256"]
            if control=="Unpacked":
                require(same,"changed order under equal-placement control")
            if same and saved==0:
                require(before["image_sha256"]==after["image_sha256"],"unexplained change")
            out["attempts"]+=1
            out["changed"]+=not same
            out["smaller"]+=saved>0
            out["cheaper"]+=old_cost>new_cost
            out["cost_before"]+=old_cost
            out["cost_after"]+=new_cost
            out["before_bytes"]+=before["length"]
            out["after_bytes"]+=after["length"]
            out["saved"]+=saved
            for k in ("run_linked","run_copies","link_bytes","generated_literals","expanded_slots",
                      "turn_parts","turn_moved","expanded_parts","prefix_four","run_work","run_evaluated"):
                out[k]+=b.get(k,0)
            for k in ("run_states","run_peak"):
                out[k]=max(out[k],b.get(k,0))
            continue
        for x,y in zip(before["events"],after["events"],strict=True):
            full=task.startswith("scan")
            fixed=("file_seeks","window_reads","directory_bytes","ranges","reopened",
                   "pushes","staged","direct","batch","directory_calls","parts_opened") if full else (
                   "sample","kind","seeks","leaves","directory")
            for k in (*fixed,"order","hash","rows","axis_pages","axis_ids","axis_bytes",
                      "axis_rejected","peak_axis_bytes","peak_pending_rows","peak_heads",
                      "peak_queue_bytes","decoded"):
                require(x[k]==y[k],"different response or schedule "+k)
            if task.endswith("_physical"):
                fields=("parts","slots","chosen","native","reverse")
                if control=="Unpacked":
                    fields+=("intervals","prefix_intervals","refills")
                    require(x["walk_updates"]>=y["walk_updates"] and
                            x["walk_comparisons"]>=y["walk_comparisons"],"extra winner repairs")
                require(all(x["walk_"+k]==y["walk_"+k] for k in fields),"different events")
            read="file_read_bytes" if full else "bytes"
            require(y[read]<=x[read],"unexplained archive traffic")
            out["requests"]+=1
            for k in (read,"local_read_bytes","rank_reads","peak_rank_bytes","sorted","buffered",
                      "walk_intervals","walk_prefix_intervals","walk_comparisons","walk_updates",
                      "walk_copies","walk_literal_reads","walk_peak_control_bytes","walk_peak_cursor_bytes",
                      "walk_packed_reads","walk_cache_reads","reorder_slots","reorder_reads"):
                a,b=x.get(k,0),y.get(k,0)
                out["before_"+k]+=a
                out["after_"+k]+=b
                out["more_"+k]+=int(b>a)
                out["less_"+k]+=int(b<a)
                out["before_peak_"+k]=max(out["before_peak_"+k],a)
                out["after_peak_"+k]=max(out["after_peak_"+k],b)
    require(complete,"missing receipt")
    return {task:dict(counts) for task,counts in totals.items()}
