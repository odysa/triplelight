"""Price every role and regenerate every local binary field from SPO.

The oracle uses Python integers for an entire gap tape, one integer per
dictionary, with the final high marker removed only after constructing it.
It never examines a Rust header to choose the placement or bit widths.
"""
from collections import Counter
import struct

import axis_check
import coalesced_check as packed
import floor_check as floor
import occurrence_check as occurrences
from panel import require

MODES={"l":"PrivateLabels","e":"PrivateEvents","b":"PrivateBoth"}
LOCAL=("private_fields","private_bytes","private_ids","private_literals","private_keys")


PATTERNS=("rankgroups","rankmirror","rankdense","rankgap","rankpatch","rankmix","densemix")


def fixture(out,name):
    """Three degree-matched controls and a six-byte rounding witness."""
    require(name in PATTERNS,"unknown alphabet fixture")
    for block in range(128):
        width=73 if name in ("rankgap","rankpatch") else 256
        rows=[]
        for i in range(width):
            owner=block*width+i
            if width==73:
                step=37 if name=="rankpatch" else 2
                s,o=owner,(65*block+step*i%65)<<49
            else:
                key=37*(i//2 if i<128 else 64+i%64)%128
                base=0 if name in ('rankmix','densemix') else block*128
                s,o=2*owner,(base+key)<<48
                if name=="rankmirror":
                    s,o=(block*128+key)<<48,2*owner
                if name in ("rankdense","densemix"):
                    s,o=owner,base+key
            rows.append((s,block+13,o))
        for row in sorted(rows):
            out.write(struct.pack("<3Q",*row))


def alphabet(ids,kind=0):
    """Encode a nonconsecutive strictly increasing support."""
    d=len(ids)
    require(2<=d<=256 and 0<=kind<7,"inline shape")
    gaps=[x-ids[0]-i for i,x in enumerate(ids) if i]
    require(gaps==sorted(gaps) and gaps[0]>=0 and gaps[-1]>0,"inline gaps")
    q=d-1
    low=min(62,max(1,gaps[-1]//q).bit_length()-1)
    high=gaps[-1]>>low
    bits=q*(1+low)+high-1
    mask=(1<<low)-1
    tape=sum((x&mask)<<(i*low) for i,x in enumerate(gaps))
    tape+=sum(1<<(q*low+i+(x>>low)) for i,x in enumerate(gaps))
    require(0<=high<512 and tape.bit_length()==bits+1,"terminal high bit")
    tape^=1<<bits
    header=q+(high<<8)+(kind<<17)+((tape&4095)<<20)
    extra=(max(0,bits-12)+7)//8
    return struct.pack("<QIB",ids[0],header,65+low)+(tape>>12).to_bytes(extra,"little")


def candidates(edges,ordinary,mode):
    """Independent enumeration of the raw/rank product in both directions."""
    from itertools import product
    n=len(edges)
    support=[Counter(v) for v in zip(*edges)]
    columns=[]
    carriers=[]
    for side,items in enumerate(support):
        ids=sorted(items)
        raw=axis_check.words(ids)
        span=ids[-1]-ids[0]
        keys=alphabet(ids) if span+1>len(ids) else None
        direct={False:raw}
        if keys and mode!="PrivateEvents":
            direct[True]=keys
        columns.append(direct)
        events={}
        if span:
            events[False]=13+floor.body(edges,side,span.bit_length())
            if keys and mode!="PrivateLabels":
                events[True]=len(keys)+floor.body(edges,side,(len(ids)-1).bit_length())
        carriers.append(events)
    for target in (None,0,1):
        choices=[carriers[i] if i==target else columns[i] for i in (0,1)]
        marked=target is not None and len(set(support[1-target].values()))>1
        base=ordinary if target is None else ((n+7)//8)*marked
        for pair in product(*choices):
            items=[values[bit] for values,bit in zip(choices,pair,strict=True)]
            cost=base+sum(val if i==target else len(val) for i,val in enumerate(items))
            yield cost,target,pair,items,support


class Bids(floor.Bids):
    """One decision per complete part, consumed before the next call."""
    inline=True

    def __init__(self,mode):
        super().__init__(mode)
        self.repriced=True

    def __call__(self,edges,ordinary):
        options=list(candidates(edges,ordinary,self.mode))
        cost,target,pair,items,support=min(options,key=lambda x:x[0])
        self.ordinal=target is not None and pair[target]
        self.keys=[sorted(c) if include else [] for c,include in zip(support,pair,strict=True)]
        self.target=target
        self.by_role={}
        self.dims=tuple(map(len,support))
        self.support_cost=[0,0]
        self.event_prices=[{},{}]
        for size,role,bits,columns,_ in options:
            self.by_role[role]=min(size,self.by_role.get(role,size))
            if role is None:
                for side in (0,1):
                    if bits[side]:
                        self.support_cost[side]=len(columns[side])
            else:
                self.event_prices[role][bits[role]]=columns[role]
        return (cost,target),items,support

    def record(self,edges,ordinary,cost,target,counts):
        super().record(edges,ordinary,cost,target,counts)
        (prior,role),_,_=occurrences.choice(edges,ordinary,floor.body)
        kept=self.by_role[role]
        require(cost<=kept<=prior,"larger inline decision")
        counts["inline_at_owner"]+=prior-kept
        counts["inline_after_owner"]+=kept-cost
        if self.mode=="PrivateBoth":
            self.opportunities(counts,len(edges),target)
        counts["inline_saved"]+=prior-cost
        counts["inline_owner_changes"]+=int(role!=target)
        counts["inline_owner_rows"]+=len(edges)*int(role!=target)
        counts["inline_matrix_to_event"]+=len(edges)*int(role is None and target is not None)
        counts["inline_event_to_matrix"]+=len(edges)*int(role is not None and target is None)
        counts["inline_event_to_event"]+=len(edges)*int(None not in (role,target) and role!=target)
        counts["inline_pairs"]+=int(all(self.keys))
        counts["inline_carriers"]+=int(self.ordinal)

    def opportunities(self,counts,n,target):
        """Partition both potential private carriers by the first exclusion."""
        for side,quotes in enumerate(self.event_prices):
            if True not in quotes:
                continue
            counts["inline_options"]+=1
            price=quotes[True]-self.support_cost[side]
            plane=((n+7)//8)*(self.dims[side]-1).bit_length()
            if price>=plane:
                counts["inline_plane"]+=1
            elif quotes[True]>=quotes[False]:
                counts["inline_raw"]+=1
            elif target!=side or not self.ordinal:
                counts["inline_other"]+=1
            else:
                counts["inline_chosen"]+=1
                counts["inline_plane_saving"]+=plane-price

    def sorted_field(self,side,labels):
        require(self.target is None,"ordinary field on an event placement")
        return alphabet(labels) if self.keys[side] else axis_check.words(labels)

    def column(self,part):
        require(self.ordinal and part.ordinal,"missing ordinal support")
        kind=1+int(part.cyclic)+2*int(part.expanded)+3*int(part.linked)
        ids=self.keys[self.target]
        rank={x:i for i,x in enumerate(ids)}
        values=[rank[x] for x in part.events]
        return alphabet(ids,kind)+occurrences.column(values,linked=part.linked)[13:]

    def charge(self,usage,literals):
        usage["largest_private_ids"]=max(usage["largest_private_ids"],sum(map(len,self.keys)))
        for side,ids in enumerate(self.keys):
            if ids:
                usage["private_fields"]+=1
                usage["private_bytes"]+=len(alphabet(ids))
                usage["private_ids"]+=len(ids)
                if self.target==side:
                    usage["private_literals"]+=literals
                    usage["private_keys"]+=len(ids)
                    usage["ordinal_reads"]+=5+packed.words(literals,(len(ids)-1).bit_length())


class Leaf:
    def __init__(self,charge):
        self.fields={k:charge[k] for k in LOCAL}
        self.peak=charge["largest_private_ids"]

    def project(self,total,*args):
        total.update(self.fields)
        total["cursor_bytes"]+=8*self.fields["private_ids"]


class Forecast(floor.Forecast):
    def __init__(self,samples,prices,mode):
        super().__init__(samples,prices,mode)
        self.selector=Bids(mode)

    def arrange(self,predicate,edges,target,counts):
        part=packed.Placed(predicate,edges,target,self.price,counts,
                           solver=floor.solve,ranked=self.selector.ordinal)
        part.private_ids=sum(map(len,self.selector.keys))
        if part.ordinal and not part.linked and self.selector.mode=="PrivateBoth":
            gain=((part.n+7)//8)*part.width-part.words
            require(part.n%8 and 1<=gain<=6,"unlinked advantage")
            counts["inline_unlinked"]+=1
        return self.record(predicate,edges,target,part)


def local_leaf(body,entry,lent,axis):
    """The physical auditor checks both columns in position_check."""
    magic,parts,n=struct.unpack_from("<8sIQ",body)
    require(magic==b"TLTILE01" and parts and n and lent is None and axis is None,"local leaf")
    return body,None,n


def report(rec,header,build):
    floor.report(rec,header,build)
    p=build["positions"]
    for key in (*LOCAL,"inline_saved","inline_owner_changes","inline_owner_rows",
                "inline_matrix_to_event","inline_event_to_matrix","inline_event_to_event",
                "inline_pairs","inline_carriers","ordinal_reads",
                "inline_at_owner","inline_after_owner","inline_options","inline_plane","inline_raw",
                "inline_other","inline_chosen","inline_plane_saving","inline_unlinked"):
        rec[key]=p.get(key,0)
    require(rec["inline_owner_rows"]==rec["inline_matrix_to_event"]+rec["inline_event_to_matrix"]+
            rec["inline_event_to_event"],"placement population")
    require(rec["inline_saved"]==rec["inline_at_owner"]+rec["inline_after_owner"],"owner decomposition")
    if header["compression"]=="PrivateBoth":
        require(rec["inline_options"]==rec["inline_plane"]+rec["inline_raw"]+rec["inline_other"]+
                rec["inline_carriers"] and rec["inline_carriers"]==rec["inline_chosen"],"opportunities")
    if header["compression"]=="PrivateLabels":
        require(not rec["inline_carriers"],"carrier disabled")
    if header["compression"]=="PrivateEvents":
        require(rec["private_fields"]==rec["inline_carriers"] and not rec["inline_pairs"],"labels disabled")
    require(rec["private_fields"]>=2*rec["inline_pairs"] and
            rec["private_bytes"]>=13*rec["private_fields"],"inline support")

def frames(records,header):
    """Keep only one case and cap in memory."""
    rows=iter(records)
    for case in header["data"]:
        oracle=next(rows)
        require(oracle["case"]==case and oracle["task"]=="truth","missing truth rows")
        for k in header["caps"]:
            frame={}
            for layout in header["arms"]:
                batch=[]
                for _ in range(15):
                    row=next(rows)
                    require((row["case"],row["k"],row["layout"])==(case,k,layout) and
                            row["status"]==0 and not row["timeout"] and "error" not in row,"incomplete packet")
                    batch.append(row)
                frame[layout]=batch
            yield frame
    footer,=rows
    require(footer["complete"],"missing footer")


def price(out,before,after,left,right):
    projected=before["layout"] not in ("occurrences","repaired")
    if projected:
        x,=before["events"]
        y,=after["events"]
        require(all(x[key]==y[key] for key in ("windows","parts","rows","scratch_bytes","replicas")),
                "different strip plan")
        a=before["audit"]
        g=a["groups"]
        guarantee=12*g+max(g,(a["owners"]+7)//8)
        saved=before["length"]-after["length"]
        require(saved>=guarantee and not y["axis_pages"] and x["framing"]-y["framing"]==12*g,
                "page substitution bound")
        out["attempts"]+=1
        out["required"]+=guarantee
        out["saved"]+=saved
        floor.measure(out,"length",before["length"],after["length"])
        for key in ("payload","navigation","framing","axis_pages","axis_ids","axis_bytes"):
            floor.measure(out,key,x[key],y[key])
    else:
        floor.construction(out,before,after,left,right)
        if before["layout"]=="occurrences":
            x,y=before["positions"],after["positions"]
            require(before["length"]-after["length"]==y["inline_saved"]-x.get("inline_saved",0),
                    "local price difference")
    for key in (*LOCAL,"inline_saved","inline_owner_changes","inline_owner_rows","inline_carriers",
                "inline_pairs","inline_matrix_to_event","inline_event_to_matrix","inline_event_to_event",
                "inline_at_owner","inline_after_owner","inline_options","inline_plane","inline_raw",
                "inline_other","inline_chosen","inline_plane_saving","inline_unlinked"):
        floor.measure(out,key,before["positions"].get(key,0),after["positions"].get(key,0))


def compare(old,new):
    """Hold the source, compiler, platform, plan and workload fixed."""
    a,b=iter(old),iter(new)
    left,right=next(a),next(b)
    require(all(left[k]==right[k] for k in ("caps","revision","binary","code","compiler","machine",
                "os","kernel","data","deadline","reserve_gib","prefix_prices")),"different experiment")
    source=left["compression"]
    target=right["compression"]
    require(source=="MinBytes" and target in MODES.values() or
            source in ("PrivateLabels","PrivateEvents") and target=="PrivateBoth","wrong controls")
    results={}
    for old_frame,new_frame in zip(frames(a,left),frames(b,right),strict=True):
        for arm,batch in old_frame.items():
            projected=arm not in ("occurrences","repaired")
            if projected and target!="PrivateBoth":
                continue
            paired=new_frame["occurrences" if projected else arm]
            totals=results.setdefault(arm,{})
            for before,after in zip(batch,paired,strict=True):
                task=before["task"]
                require((task,before["order"])==(after["task"],after["order"]),"wrong packet")
                out=totals.setdefault(task,Counter())
                if task=="build":
                    price(out,before,after,left,right)
                    continue
                full=task.startswith("scan")
                read="file_read_bytes" if full else "bytes"
                seek="file_seeks" if full else "seeks"
                for x,y in zip(before["events"],after["events"],strict=True):
                    floor.response(out,task,x,y,same_queue=not projected)
                    floor.measure(out,"pending",x["peak_pending_rows"],y["peak_pending_rows"])
                    for key in LOCAL:
                        name=("walk_" if task.endswith("_physical") else "")+key
                        floor.measure(out,key,x.get(name,0),y.get(name,0))
                    if full or not projected:
                        require(y[read]<=x[read] and y[seek]<=x[seek],"uncovered I/O")
                    else:
                        delta=y[read]-x[read]
                        out["extra_bytes"]+=max(delta,0)
                        out["worst_bytes"]=max(out["worst_bytes"],delta)
                        out["extra_seeks"]+=max(y[seek]-x[seek],0)
                        out["rejected_losses"]+=int(delta>0 and x["axis_rejected"]>0)
                        out["loss_"+x["kind"]]+=int(delta>0)
    size=len(left["data"])*len(left["caps"])
    for report in results.values():
        require(report["build"]["attempts"]==size,"missing archive")
        for task,width in (("scan",6),("peek",120)):
            for side in ("","_physical"):
                require(report[task+side]["requests"]==size*width,"missing queries")
    return results
