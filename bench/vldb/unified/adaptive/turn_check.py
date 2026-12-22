"""Raw edge costs for physical peer rotations.

The graph does not supply pivot addresses. Read its aligned lists from
one verified part before comparing against optimized physical order.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import pairwise
import ordered_check
from panel import require
import route_check


def cost(groups):
    """Sorted labels only as ordinal metadata, in PHYSICAL order."""
    flat=[s for part in groups for s in part]
    reverse=1+sum(a[2]>b[2] for a,b in pairwise(flat))
    native=1+sum(a[0]+1!=b[0] for a,b in pairwise(flat))
    return reverse,native


def rotate(groups,cuts):
    return [part[at:]+part[:at] for part,at in zip(groups,cuts,strict=True)]


class Curve:
    def __init__(self,values):
        self.n=len(values)
        self.arcs=route_check.options(values)
        self.runs=1+sum(left[-1]>right[0] for left,right in pairwise(values))
        require(all(x[0]<=y[0] for x,y in pairwise(self.arcs.values())),"crossed closures")
        # A response is (negative native excess, selected starts).
        table=[{} for _ in values]
        table[0][0]=(0,())
        for i in range(self.n-1):
            for n,(v,starts) in table[i].items():
                table[i+1][n]=max(table[i+1].get(n,(v,starts)),(v,starts))
                if i in self.arcs:
                    j=self.arcs[i][0]
                    choice=(v+1-2*(j-i),starts+(i,))
                    table[j][n+1]=max(table[j].get(n+1,choice),choice)
        self.paths=table[-1]
        self.penalties=[-self.paths[a][0] for a in range(len(self.paths))]
        self.marginal=[y-x for x,y in pairwise(self.penalties)]
        require(all(v>=3 and v%2 for v in self.marginal)
                and self.marginal==sorted(self.marginal),"nonconvex head tradeoff")

    def select(self,price):
        # A price tie favors lower native cardinality.
        return sum(price>delta for delta in self.marginal)

    def cuts(self,savings):
        pivots=[0]*self.n
        for i in self.paths[savings][1]:
            j,chain=self.arcs[i]
            pivots[i+1:j]=chain
        return pivots

    def scores(self):
        return [(self.runs-a,1+extra) for a,extra in enumerate(self.penalties)]


def allocate(curves,budget):
    require(budget>=0,"negative native budget")
    costs=sorted((v,part,j) for part,c in enumerate(curves)
                 for j,v in enumerate(c.marginal))
    repair=[0]*len(curves)
    for v,part,j in costs:
        if budget<v:
            break
        require(repair[part]==j,"missing marginal predecessor")
        repair[part]+=1
        budget-=v
    return repair,budget

def partition(edges,target):
    ordinal=[]
    original=sorted(edges,key=lambda e:(e[1-target],e[target]))
    for i,e in enumerate(original):
        if not i or e[1-target]!=original[i-1][1-target]:
            ordinal.append([])
        ordinal[-1].append((i,i,e[target]))
    labels=[[v for _,_,v in group] for group in ordinal]
    return original,ordinal,labels


class Arrangement:
    """Describe a complete physical permutation without reading rank planes."""
    def __init__(self,predicate,target,original,arranged,moved,expanded):
        self.p=predicate
        self.carrier=2*target
        self.n=n=len(original)
        self.runs,self.native=cost(arranged)
        self.expanded=expanded
        self.cyclic=bool(moved and not expanded)
        self.rows=[original[i] for g in arranged for i,_,_ in g]
        self.inverse=[0]*n
        for pos,item in enumerate(item for group in arranged for item in group):
            self.inverse[item[0]]=pos
        self.events=[e[target] for e in self.rows]
        self.width=(max(self.events)-min(self.events)).bit_length()
        self.words=8*((self.width*n+63)//64)
        marked=len({len(row) for row in arranged})>1
        self.moved=moved
        self.restore=n*(1+int(marked))+moved if moved else 0

    def project(self,total,first,labels=None,axis=None,fixed=(),lower=None):
        reverse=first==self.carrier
        chains=[]
        for position in (range(self.n) if reverse else self.inverse):
            if fixed or lower:
                s,o=self.rows[position]
                row=(labels[s] if axis==0 else s,self.p,labels[o] if axis==2 else o)
                if any(row[i]!=v for i,v in fixed) or (lower and row[lower[0]]<lower[1]):
                    continue
            value=self.events[position]
            if (not chains or chains[-1][-1][1]+1!=position or
                    (reverse and value<chains[-1][-1][0])):
                chains.append([])
            chains[-1].append((value,position))
        require(len(chains)<=(self.runs if reverse else self.native),"additional interval")
        total["turn_reverse" if reverse else "turn_native"]+=len(chains)
        field=first//2
        total["prefix_intervals"]+=len(chains)+sum(
            self.rows[a][field]!=self.rows[b][field]
            for group in chains for (_,a),(_,b) in pairwise(group))
        total["reorder_slots"]+=self.moved
        total["reorder_reads"]+=self.restore
        ordered_check.account(total,self,first,(chains,self.width))


# This observer uses independent cardinality curves. The producer uses
# one scalar price and does not construct a curve or inverse permutation.
class Physical(Arrangement):
    def __init__(self,predicate,edges,target,price,counts):
        original,ordinal,labels=partition(edges,target)
        n=len(original)
        curve=Curve(labels)
        saved=curve.select(price)
        cuts=curve.cuts(saved)
        moved=sum(len(row) for row,pivot in zip(labels,cuts,strict=True) if pivot)
        super().__init__(predicate,target,original,rotate(ordinal,cuts),moved,False)
        require((self.runs,self.native)==curve.scores()[saved],"unachievable point")
        counts["turn_parts"]+=int(self.cyclic)
        counts["turn_breaks"]+=sum(bool(x) for x in cuts)
        counts["turn_original"]+=curve.runs
        counts["turn_reverse"]+=self.runs
        counts["turn_native"]+=self.native
        counts["turn_saved"]+=saved
        counts["turn_extra"]+=self.native-1
        counts["turn_reorder_reads"]+=self.restore
        counts["turn_moved"]+=self.moved
        if price>3 and n>=4 and len(labels)>=3:
            # A successful comparison advances the right pointer.
            # A failed comparison advances the left one.
            comparisons=len(labels)-1
            for left,right in pairwise(labels):
                if left[-1]>right[0]:
                    comparisons+=bisect_left(right,left[-1])+bisect_right(left,right[-1])
            counts["turn_comparisons"]+=comparisons+sum(k+1 for k in cuts if k)
            counts["turn_peak"]=max(counts["turn_peak"],n+3*len(labels))
        for amount in curve.marginal:
            counts["delta_"+str(amount)]+=1


class Forecast(ordered_check.Forecast):
    def __init__(self,samples,price):
        super().__init__(samples)
        self.price=price

    def arrange(self,predicate,edges,target,counts):
        return Physical(predicate,edges,target,self.price,counts)

    def capture(self,profiles,entry,edges,labels,axis):
        for first,total in self.full.items():
            bill=Counter()
            for p in profiles:
                p.project(bill,first)
            ordered_check.add(total,bill)
        for (fixed,lower,first),indices in self.requests.items():
            if lower and entry.high[lower[0]]<lower[1]:
                continue
            if not all(entry.low[k]<=x<=entry.high[k] and (axis!=k or x in labels)
                       for k,x in fixed):
                continue
            bill=Counter()
            for p in profiles:
                p.project(bill,first,labels,axis,fixed,lower)
            for i in indices:
                ordered_check.add(self.peek[i],bill)


def report(rec,header,build):
    event,=build["events"]
    price=header["turn_price"]
    p=build["positions"]
    fields=("parts","breaks","original","reverse","native","saved","extra",
            "reorder_reads","moved","comparisons","peak")
    for key in fields:
        name="turn_"+key
        rec[name]=p.get(name,0)
    require(event["turn_price"]==(0 if rec["layout"]=="repaired" else price),"orientation price")
    require((event["reorder_reads"],event["reorder_slots"])==
            (rec["turn_reorder_reads"],rec["turn_moved"]),"normalization work")
    spectrum={int(k[6:]):v for k,v in p.items() if k.startswith("delta_")}
    require(all(k>=3 and k%2 and v>0 for k,v in spectrum.items()),"marginal costs")
    saved=sum(v for k,v in spectrum.items() if k<price)
    extra=sum(k*v for k,v in spectrum.items() if k<price)
    require(saved==rec["turn_saved"]==rec["turn_original"]-rec["turn_reverse"],"run savings")
    require(extra==rec["turn_extra"]==2*rec["turn_breaks"]+saved,"native penalty")
    require(rec["turn_native"]==p.get("generated_parts",0)+extra,"native ownership")
    require(price*saved>=extra and rec["turn_peak"]<=4*rec["k"],"construction bound")
    rec["marginal"]=spectrum
    full=build["walk"]["full"]
    for key in ("turn_native","turn_reverse"):
        require(sum(f.get(key,0) for f in full)==rec[key],"interval census")
    require(rec["scan"]["intervals"]==3*(rec["turn_native"]+rec["turn_reverse"]),"six orders")
    require(rec["scan"]["slots"]==6*p.get("generated_slots",0),"full coverage")


def compare(old,new):
    """Pair each physical request before aggregating any layout or case."""
    baseline=iter(old)
    candidate=iter(new)
    left,right=next(baseline),next(candidate)
    restricted=False
    if "prefix_prices" in right:
        restricted=left["cyclic_only"] and not right["cyclic_only"]
        require((restricted and left["prefix_prices"]==right["prefix_prices"]) or
                (left["prefix_prices"]==[0]*4 and not left["cyclic_only"]),"prefix controls")
    else:
        require(left["turn_price"]==0 and right["turn_price"]>0,"price controls")
    require(all(left[k]==right[k] for k in ("format","arms","caps","revision","binary","code","compiler",
                                                "machine","os","kernel","data","deadline","reserve_gib")),
            "incompatible measurements")
    total={"build":Counter()}
    for task in ("scan","peek","scan_physical","peek_physical"):
        total[task]=Counter()
    complete=False
    for before,after in zip(baseline,candidate,strict=True):
        require(not complete,"records after receipt")
        if "complete" in after:
            require(before["complete"] and after["complete"],"incomplete experiment")
            complete=True
            continue
        require(all(before[k]==after[k] for k in ("case","k","task","layout","order")),"packet")
        require(all(e["status"]==0 and not e["timeout"] and "error" not in e
                    for e in (before,after)),"failed arm")
        task=after["task"]
        if task=="truth":
            continue
        out=total[task]
        if task=="build":
            base=before["positions"]
            new=after["positions"]
            left,=before["events"]
            right,=after["events"]
            require(before["length"]==after["length"],"changed archive size")
            changed=new.get("expanded_parts" if restricted else "turn_parts",0)>0
            require(changed==(before["image_sha256"]!=after["image_sha256"]),"unexplained file change")
            require(all(left[k]==right[k] for k in ("image_bytes","navigation","payload","framing",
                "replicas","axis_bytes","directory_bytes","window_bytes","generated_parts",
                "generated_slots","peak_rank_bytes","representatives","rank_planes","windows","parts")),
                "changed placement")
            same=("turn_original","parts","gaps","body","carrier_o","carrier_s","reassigned",
                  "activated","retired","rotated")
            require(all(base.get(k)==new.get(k) for k in same),"different offer")
            require({k:v for k,v in base.items() if k.startswith("delta_")}==
                    {k:v for k,v in new.items() if k.startswith("delta_")},"different price curve")
            out["attempts"]+=1
            out["changed"]+=changed
            out["bytes"]+=before["length"]
            for k in ("turn_parts","turn_original","turn_reverse","turn_native","turn_saved",
                      "turn_extra","turn_reorder_reads","turn_moved","turn_comparisons"):
                out[k]+=new.get(k,0)
            continue
        for x,y in zip(before["events"],after["events"],strict=True):
            full=task.startswith("scan")
            path=("file_bytes","file_read_bytes","file_reads","file_seeks","window_reads",
                  "window_bytes","directory_bytes","ranges","reopened","repeat_bytes",
                  "pushes","staged","direct","batch","storage_bytes","upper_bytes",
                  "directory_calls","parts_opened") if full else (
                  "sample","kind","bytes","reads","seeks","leaves","images","directory")
            for key in (*path,"order","hash","rows","axis_pages","axis_ids","axis_bytes",
                        "axis_rejected","peak_axis_bytes","peak_pending_rows","peak_heads",
                        "peak_queue_bytes","decoded"):
                require(x[key]==y[key],"changed response or I/O "+key)
            if task.endswith("_physical"):
                require(all(x["walk_"+k]==y["walk_"+k] for k in
                            ("parts","slots","chosen","native","reverse")),"different selection")
                require(not x["reorder_reads"] and not y["reorder_reads"],"unpaid inverse")
                # A new head can avoid a packed refill. Show two explicit
                # prices for publishing that head, separately from reads.
                for price in (16,64):
                    delta=y["local_read_bytes"]-x["local_read_bytes"]
                    delta+=price*(y["walk_intervals"]-x["walk_intervals"])
                    out[f"delta_head_{price}"]+=delta
                    out[f"less_head_{price}"]+=int(delta<0)
                    out[f"more_head_{price}"]+=int(delta>0)
            out["requests"]+=1
            for key in ("local_read_bytes","walk_intervals","walk_comparisons",
                        "walk_peak_cursor_bytes","walk_packed_reads","walk_cache_reads","walk_prefix_intervals",
                        "walk_peak_control_bytes","reorder_slots","reorder_reads"):
                a,b=x.get(key,0),y.get(key,0)
                out["before_"+key]+=a
                out["after_"+key]+=b
                out["more_"+key]+=int(b>a)
                out["less_"+key]+=int(b<a)
                out["before_peak_"+key]=max(out["before_peak_"+key],a)
                out["after_peak_"+key]=max(out["after_peak_"+key],b)
    require(complete,"missing receipt")
    return {task:dict(v) for task,v in total.items()}
