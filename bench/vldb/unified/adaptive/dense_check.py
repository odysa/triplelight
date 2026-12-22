"""Independent rectangle, deficit and binary-probe bounds from the raw relation."""
from bisect import bisect_left
from collections import Counter,defaultdict
from itertools import groupby
from operator import itemgetter

from disk_panel import sha
import join_model
from panel import require
import sweep_check
import sweep_panel as scans

VERSION="tl-dense-sweep-1"
PLANS=("Combined","Rectangles","Missing","Search")
PROOF="dense"
CASES=(*scans.CASES,"pinhole","streak","edges","striped","rescue","break")
BUDGETS=(0,scans.BYTES)
EVENTS=("full_groups","full_slots","missing_groups","holes","local_reads",
        "full_segments","full_entries","search_segments","search_entries",
        "search_calls","search_reads")


def generated(name):
    if name=="rescue":
        for x in range(16):
            for y in range(32768):
                if x!=y%16:
                    yield x,7,y
        return
    if name=="break":
        # One more absent rank changes the scalar probe decision.
        for x in range(128):
            for p in (7,9):
                for y in range(257):
                    if (x+17*y)%128 >= (15 if p==7 else 16):
                        yield x,p,y
        return
    for x in range(1037):
        for y in range(193):
            if name=="pinhole":
                keep=x%1024!=y*47%1024
            elif name=="streak":
                keep=(x+37*y)%1024>=65
            elif name=="edges":
                keep=(x%1024 not in (0,1023)) or y%5==0
            elif name=="striped":
                keep=(x+3*y)%16>=7
            else:
                raise ValueError("unregistered case")
            if keep:
                yield x,(1<<64)-1,y


def fixture(case,source,folder,guard):
    if case in scans.CASES:
        return scans.fixture(case,source,folder,guard)
    path=folder/"rows.bin"
    with path.open("xb") as output:
        prior=None
        for row in generated(case):
            require(prior is None or prior<row,"non-strict generated order")
            output.write(scans.TRIPLE.pack(*row))
            prior=row
    return path,dict(rows=path.stat().st_size//24,dump_sha256=sha(path))


def probes(height,rows):
    """Only raw gaps decide where insertion points occur. Count the comparisons
    of Python's bisect on virtual slot numbers, independent of Rust's decoder."""
    total=calls=start=0
    def measured(i):
        nonlocal total
        total+=1
        return i
    for i,row in enumerate((*rows,height)):
        if row>(rows[i-1]+1 if i else 0):
            calls+=1
            require(bisect_left(range(len(rows)),i,start,key=measured)==i,"virtual index")
            start=i
    require(calls<=height-len(rows) and total<=calls*len(rows).bit_length(),"probe bound")
    return calls,total


def columns(height,groups):
    """Three cost classes count a segment once, independently of the orientation."""
    full=Counter()
    search=Counter()
    for rows in groups.values():
        n=len(rows)
        if height==n:
            full.update(full_segments=1,full_entries=n)
        elif (height-n)*n.bit_length()<n:
            calls,reads=probes(height,rows)
            search.update(search_segments=1,search_entries=n,search_calls=calls,search_reads=reads)
    return full,search


def decode(counter,method,span,classes,b):
    reads=span
    if method!="Combined":
        full,search=classes
        counter.update(full)
        reads-=full["full_entries"]
        if method=="Search":
            counter.update(search)
            reads+=search["search_reads"]-search["search_entries"]
    require(0<=reads<=span,"too many local probes")
    counter["local_reads"]+=reads
    counter["traffic"]+=8*b*reads


def forward(cost,method,h,span,t,cap,b,classes,start):
    if h==1:
        cost["direct"]+=1
        return
    gaps=h*t-span
    if method!="Combined" and not gaps:
        cost.update(full_groups=1,full_slots=span)
        return
    negative=method in ("Missing","Search") and gaps<span
    n=gaps if negative else span
    if n.bit_length()+(t-1).bit_length()>32:
        cost.update(oversized=1,fallback=h)
        return
    if not cap:
        cost.update(refused=1,fallback=h)
        return
    if negative:
        cost.update(missing_groups=1,holes=n)
    decode(cost,method if negative else "Combined",span,classes,b)
    terminals=(start+span+63)//64-start//64
    writes=4*(2*n+h)
    cost.update(links=n,batches=1,writes=writes,traffic=writes+8*terminals,entries=h+n)

def blank():
    return [{plan:Counter() for plan in PLANS} for _ in (0,1)]


def census(edges,height,b,k,cap):
    forward_cost,reverse_cost=blank()
    active=cap or (len(edges)-1)>>k==0
    width=1<<b
    rows=iter(groupby(edges,itemgetter(0)))
    start=0
    for begin in range(0,height,width):
        h=min(width,height-begin)
        targets=defaultdict(list)
        for x in range(h):
            _,run=next(rows)
            for _,y in run:
                targets[y].append(x)
        span=sum(map(len,targets.values()))
        classes=columns(h,targets)
        for method in PLANS:
            forward(forward_cost[method],method,h,span,len(targets),cap,b,classes,start)
            if active:
                decode(reverse_cost[method],method,span,classes,b)
        start+=span
    require(start==len(edges) and next(rows,None) is None,"band partition")
    return forward_cost,reverse_cost


def forecast(source,image,queries,cap,layout):
    info=sweep_check.forecast(source,image,queries,cap,layout)
    parts=defaultdict(list)
    for x,p,y in join_model.triples(source):
        parts[p].append((x,y))
    reader=sweep_check.Reader(image)
    reader.take("<8sIQ")
    totals=blank()
    cuts={}
    for p,edges in sorted(parts.items()):
        key,n,a,_,_,b,k=reader.part(5 if layout=="bands" else 6)
        require(key==p and n==len(edges),"predicate shape")
        cuts[p]=census(edges,a,b,k,cap)
        for side in (0,1):
            for plan in PLANS:
                totals[side][plan].update(cuts[p][side][plan])
    for (rank,fixed,value),result in zip(queries,info["operations"],strict=True):
        if result is None:
            continue
        side=int(sweep_check.ORDERS[rank].replace("p","")[0]=="o")
        events=cuts[value][side] if fixed else totals[side]
        if side==0:
            require(all(events["Combined"][k]==v for k,v in result["band"].items()),
                    "edge control")
        result.update(forward=side==0,events=events)
    return info


def verify(row,expected,cap):
    projection=expected
    fields=Counter()
    if expected:
        plan=row["plan"]
        fields=Counter(expected["events"][plan])
        parts=expected["events"]["Combined"]
        if expected["forward"]:
            projection=dict(expected,band=fields)
            require(row["band_writes"]==fields["writes"],"scratch writes")
        require(row["local_reads"]<=row["rows"] and
                row["search_reads"]<=row["search_entries"] and
                row["holes"]<=row["band_links"],"deficit bound")
        if fields["fallback"]==parts.get("fallback",0):
            require(fields["traffic"]<=parts.get("traffic",0) and
                    fields["writes"]<=parts.get("writes",0),"traffic bound")
        row["other_reads"]=row["read_bytes"]-fields["traffic"]
        row["other_buffered"]=row["buffered"]-fields["entries"]
        require(min(row["other_reads"],row["other_buffered"])>=0,"traffic accounting")
    require(all(row[key]==fields[key] for key in EVENTS),"dense work")
    sweep_check.verify(dict(row,plan="Combined"),projection,cap)


def paired(readers):
    old=readers["Combined"]
    if old["fallback"]:
        for row in readers.values():
            require(all(row[key]==value for key,value in old.items() if key not in ("plan","times")),
                    "unrelated path")
        return
    for row in readers.values():
        for k in ("heads","tails","ties","heap","controls","inspected","predicates"):
            require(row[k]==old[k],"queue schedule")
        if row["band_fallback"]==old["band_fallback"]:
            require(row["other_reads"]==old["other_reads"] and
                    row["other_buffered"]==old["other_buffered"],"unexplained traffic")
            require(row["local_reads"]<=old["local_reads"] and
                    row["band_links"]<=old["band_links"],"extra work")
    require(readers["Missing"]["band_links"]==readers["Search"]["band_links"],
            "probe decision changed omissions")
