"""Independent event frequencies, merge costs and delayed-table decisions."""
from collections import Counter
from dataclasses import dataclass

import natural_check
import private_check
from panel import require

PLANS={"natural":"Runs","histogram":"Histogram","static":"Static","adaptive":"Adaptive"}
MODES=("rows","infer",*PLANS)
TABLES=tuple("table_"+key for key in ("parts","rows","bins","keys","writes","replayed",
                                     "provisional","replay_reads","avoided"))
COLUMNS=tuple("run_"+key for key in private_check.LOCAL)
FIELDS=(*natural_check.FIELDS,"copies","literal_reads",*TABLES,*COLUMNS)


PROBES=("stair8","stair16","links16","linkswide","links32","links32late")


def write(out,key):
    """Dense owners and fixed physical event order in every strip."""
    import struct
    for block in range(128):
        if key=="stair8":
            ranks=[*range(1,8),0]
            step=33
        elif key=="stair16":
            ranks=[*range(0,16,2),*range(1,16,2)]
            step=17
        elif key=="links32late":
            ranks=[5*(i//8)%32 for i in range(256)]
            step=1
        elif key=="links32":
            ranks=[(i//4)%32 for i in range(256)]
            step=1
        else:
            require(key in ("links16","linkswide"),"unknown degree fixture")
            ranks=[5*(i//8)%16 for i in range(256)]
            step=1<<48 if key=="linkswide" else 1
        edges=[(block*(1<<56)+step*rank,13,block*len(ranks)+i)
               for i,rank in enumerate(ranks)]
        for row in sorted(edges):
            out.write(struct.pack("<3Q",*row))


def bill():
    return {plan:Counter({key:0 for key in (*FIELDS,"ordered","held","peak_run_bytes")})
            for plan in PLANS}


def fits(n,bins,literals,runs,provisional=0):
    return max(bins-n,bins-20*runs,bins+min(bins,literals)+provisional+1-n-2*runs)<=0


def bytes_held(count):
    return 16*max(4,1<<(count-1).bit_length())


@dataclass(frozen=True,slots=True)
class Labels:
    fields:dict
    peak:int

    def add(self,requests,bills):
        for usage in bills.values():
            for key,count in self.fields.items():
                usage["run_"+key]+=count
            usage["peak_run_bytes"]=max(usage["peak_run_bytes"],8*self.peak)


@dataclass(frozen=True,slots=True)
class Event:
    predicate:int
    carrier:int
    lists:int
    size:int
    distinct:int
    literals:int
    mask:int
    words:int
    runs:int
    reload:int
    matches:int
    duels:int
    ordinal:bool
    private:int
    domain:int

    @classmethod
    def profile(cls,part):
        """Sort all active events with a run tiebreaker only in the oracle."""
        groups=[]
        literal=extra=0
        for x in part.events:
            if not groups or x<groups[-1][-1]:
                groups.append([])
            elif part.linked and x==groups[-1][-1]:
                continue
            else:
                split=(literal*part.width)%64+part.width>64
                extra+=9+8*split+8*part.ordinal
            groups[-1].append(x)
            literal+=1
        require(len(groups)==part.runs and literal==part.literal_count,"literal partition")
        mask=(part.n+6)//8 if part.linked else 0
        if mask:
            extra+=part.n-part.runs
        owners=len({pair[1-part.carrier//2] for pair in part.rows})
        distinct=len(set(part.events))
        domain=distinct if part.ordinal else 1<<part.width
        require(2<=distinct<=min(domain,literal),"event alphabet")
        return cls(part.p,part.carrier,owners,part.n,distinct,literal,mask,part.words,
                   part.runs,extra,*natural_check.tournament(groups),part.ordinal,
                   getattr(part,"private_ids",0),domain)

    def charge(self,key,out):
        n,r,c,d=self.size,self.runs,self.literals,self.distinct
        bins=self.domain
        initial=(c+bins-1)//bins if self.mask else 1
        require(1<=initial<=r,"unsafe run lower bound")
        immediate=fits(n,bins,c,initial)
        delayed=key=="adaptive" and not immediate and fits(n,bins,c,r,r)
        use=bins<=256 and key!="natural" and (key=="histogram" or immediate or delayed)
        out["run_keys"]+=d
        if use:
            out["table_parts"]+=1
            out["table_rows"]+=n
            out["table_keys"]+=d
            out["table_bins"]+=bins
            out["table_writes"]+=bins+c
            out["table_avoided"]+=r
            out["table_replayed"]+=int(delayed)
            out["table_provisional"]+=r*delayed
            replay=(5+self.words+self.mask)*delayed
            out["table_replay_reads"]+=replay
            out["packed_reads"]+=replay+8*d*self.ordinal
            out["cache_reads"]+=bins+c
            out["held"]+=bins+d+r*delayed
            return max(bytes_held(r)*delayed,bins)
        out["active_runs"]+=r
        out["refills"]+=n-r
        out["copies"]+=n-c
        out["literal_reads"]+=(c-r)*bool(self.mask)
        out["packed_reads"]+=self.reload
        out["matches"]+=self.matches
        out["duels"]+=self.duels
        out["cache_reads"]+=10*n+4*self.matches+16*self.duels+(c-r)*bool(self.mask)
        out["ordered"]+=c*(r>1)
        out["held"]+=n+2*r-1
        return bytes_held(r)+4*r

    def add(self,requests,bills):
        target=(self.predicate,self.carrier) in requests
        owner=(self.predicate,2-self.carrier) in requests
        for key,out in bills.items():
            out["run_parts"]+=1
            out["run_events"]+=self.size
            out["adjacency_lists"]+=self.lists
            out["natural_runs"]+=self.runs
            out["peer_rows"]+=self.size*owner
            out["target_rows"]+=self.size*target
            out["unselected_rows"]+=self.size*(not target and not owner)
            out["packed_reads"]+=13+self.words+2*self.mask+8*self.literals*self.ordinal
            memory=self.mask+8*self.private
            if target:
                memory+=self.charge(key,out)
            out["peak_run_bytes"]=max(out["peak_run_bytes"],memory)


def profile(part):
    if isinstance(part,private_check.Leaf):
        return Labels(part.fields,part.peak)
    return Event.profile(part)


def compare(mode,event,forecast,modes,index):
    """Check equal masks, exact table traffic and charged scratch per request."""
    require(event["grouping"]==PLANS[mode],"reduction mode")
    for key in (*FIELDS,"peak_run_bytes"):
        require(event[key]==forecast[key],
                f"{mode} sample {index} {key} got {event[key]} expected {forecast[key]}")
    inverse=modes["infer"][index]
    for key in ("bytes","seeks","leaves","axis_pages","axis_bytes","axis_ids","peak_pairs",
                "peak_slots","peak_heads","descriptor_rows","owner_rows","matrix_rows",
                "separated","coalesced","peak_queue_bytes","peak_axis_bytes"):
        require(event[key]==inverse[key],"physical plan mismatch "+key)
    for key in private_check.LOCAL:
        require(event["run_"+key]==inverse[key],"support mismatch "+key)
    require(event["generated_slots"]==0 and event["run_events"]==inverse["generated_slots"],
            "unaccounted event input")
    require(event["local_read_bytes"]>=event["packed_reads"]+event["cache_reads"],"local read total")
    order=inverse["generated_literals"]-inverse["private_literals"]
    buffers=(inverse["generated_slots"]+2*order+inverse["expanded_slots"]+
             inverse["representatives"]-inverse["private_keys"]+inverse["reorder_slots"])
    require(event["sorted"]+order==inverse["sorted"]+forecast["ordered"],"hidden ordering")
    require(event["buffered"]+buffers==inverse["buffered"]+forecast["held"],"hidden scratch")
    reference=modes["natural"][index]
    require(reference["active_runs"]==event["active_runs"]+event["table_avoided"],
            "unexplained run suppression")
    def common(row):
        return row["local_read_bytes"]-row["packed_reads"]-row["cache_reads"]
    require(common(event)==common(reference),"changed cursor reads")
    if mode in ("static","adaptive"):
        for key in ("local_read_bytes","sorted","buffered","peak_run_bytes"):
            require(event[key]<=reference[key],"uncertified "+key)
    if mode=="adaptive":
        require(event["table_parts"]==modes["static"][index]["table_parts"]+event["table_replayed"],
                "delayed admissions")
