"""Independent multiset order and comparator certificates for direct counts."""
from collections import Counter
from dataclasses import dataclass
import struct

from panel import require


RUNS=tuple(f"runs{i}" for i in (1,2,4,8,16,32))


def write_runs(out,kind):
    width=int(kind[4:])
    count=64//width
    for block in range(256):
        for i in range(64):
            j=(i%count)*width+i//count
            for k in (0,1):
                out.write(struct.pack("<3Q",64*block+i,13,(128*block+2*j+k)*65537))


def tournament(groups):
    """Sort the actual multiset once. Count surviving sibling subtrees
    by static leaf masks, independently of the Rust tournament updates.
    Resolve ties by increasing physical run number.
    """
    count=len(groups)
    below=[0]*(2*count)
    events=[]
    def walk(i):
        if i>=count:
            j=i-count
            below[i]=1<<j
            events.extend((v,j,k+1==len(groups[j])) for k,v in enumerate(groups[j]))
        else:
            walk(i*2)
            walk(i*2+1)
            below[i]=below[i*2]|below[i*2+1]
    walk(1)
    matches=duels=count-1
    live=(1<<count)-1
    for _,j,last in sorted(events,key=lambda e:e[:2]):
        if last:
            live^=1<<j
        parent=(count+j)//2
        while parent:
            matches+=1
            duels+=int(bool(live&below[2*parent]) and bool(live&below[2*parent+1]))
            parent//=2
    require(live==0,"unsettled runs")
    return matches,duels


@dataclass(frozen=True,slots=True)
class Profile:
    p:int
    carrier:int
    n:int
    lists:int
    keys:int
    runs:int
    words:int
    refills:int
    matches:int
    duels:int

    def add(self,requests,bill):
        target=(self.p,self.carrier) in requests
        peer=(self.p,2-self.carrier) in requests
        bill["run_parts"]+=1
        bill["run_events"]+=self.n
        bill["adjacency_lists"]+=self.lists
        bill["natural_runs"]+=self.runs
        bill["packed_reads"]+=13+self.words
        if peer:
            bill["peer_rows"]+=self.n
        elif not target:
            bill["unselected_rows"]+=self.n
        if target:
            bill["target_rows"]+=self.n
            bill["active_runs"]+=self.runs
            bill["refills"]+=self.n-self.runs
            bill["run_keys"]+=self.keys
            bill["packed_reads"]+=self.refills
            bill["matches"]+=self.matches
            bill["duels"]+=self.duels
            bill["cache_reads"]+=10*self.n+4*self.matches+16*self.duels
            bill["max_runs"]=max(bill["max_runs"],self.runs)
            bill["ordered"]+=self.n*int(self.runs>1)
            bill["held"]+=self.n+2*self.runs-1


def profile(predicate,edges,target):
    rows=sorted(edges,key=lambda e:(e[1-target],e[target]))
    seen={e[target] for e in rows}
    width=(max(seen)-min(seen)).bit_length()
    owner_count=len({e[1-target] for e in rows})
    n=len(rows)
    groups=[]
    extra=0
    for i,row in enumerate(rows):
        value=row[target]
        if i==0 or value<rows[i-1][target]:
            groups.append([])
        else:
            extra+=9+8*int((i*width)%64+width>64)
        groups[-1].append(value)
    require(1<=len(groups)<=owner_count<=n,"descent count")
    return Profile(predicate,2*target,n,owner_count,len(seen),len(groups),
                   8*((n*width+63)//64),extra,*tournament(groups))


FIELDS=("run_parts","run_events","adjacency_lists","natural_runs","packed_reads",
        "peer_rows","target_rows","unselected_rows","active_runs","refills",
        "run_keys","matches","duels","cache_reads")


def bill():
    return Counter({k:0 for k in (*FIELDS,"max_runs","ordered","held")})


def compare(event,baseline,estimate):
    for key in FIELDS:
        require(event[key]==estimate[key],"natural count "+key)
    for key in ("bytes","seeks","leaves","axis_pages","peak_pairs","peak_slots","peak_heads",
                "descriptor_rows","owner_rows","matrix_rows","separated","coalesced"):
        require(event[key]==baseline[key],"changed physical plan "+key)
    require(event["generated_slots"]==0 and event["run_events"]==baseline["generated_slots"],
            "unaccounted inverse")
    require(event["local_read_bytes"]>=event["packed_reads"]+event["cache_reads"],"hidden local work")
    require(event["sorted"]+baseline["generated_slots"]==baseline["sorted"]+estimate["ordered"],
            "hidden merge order")
    require(event["buffered"]+3*baseline["generated_slots"]+baseline["representatives"]+baseline.get("reorder_slots",0)==
            baseline["buffered"]+estimate["held"],"hidden merge memory")
    r=estimate["max_runs"]
    upper=0 if not r else 16*max(4,1<<(r-1).bit_length())+4*r
    require(20*r<=event["peak_run_bytes"]<=upper,"unexplained tournament memory")
