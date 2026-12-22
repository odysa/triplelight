"""Verify heap runs and live-band envelopes independently from source triples."""
from collections import Counter,defaultdict
from itertools import groupby
from operator import itemgetter

from disk_panel import sha
import join_model
from panel import require
import sweep_check
import sweep_panel as scans

VERSION="tl-rank-frontier-1"
PLANS=("Turns","Combined","Batch","Deferred","Released")
PROOF="runs"
CASES=(*scans.CASES,"apart","stair","weave","stacks")
BUDGETS=(0,96,4095,4096,16383,16384,scans.BYTES)


def generated(name):
    if name=="apart":
        for i in range(64):
            p=(i*23)%64
            for x in range(256):
                for y in range(3):
                    yield 2048*i+x,p,2048*i+3*((13*x)%257)+y
    elif name=="stair":
        for i in range(128):
            p=i%16
            for x in range(1024):
                for y in range(3):
                    yield 1024*i+x,p,1024*i+3*((x*71)%257)+y
    elif name=="weave":
        for x in range(512):
            for p in range(64):
                yield x,p,x
    elif name=="stacks":
        for x in range(1024):
            for p in range(32):
                for y in range(4):
                    yield x,p,4*x+y
    else:
        raise ValueError("unregistered case")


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


def overlap(events):
    """Closed integer ID intervals. Python successors of u64::MAX are valid."""
    live=peak=0
    for x in sorted(events):
        live+=events[x]
        peak=max(peak,live)
        require(live>=0,"interval underflow")
    require(live==0,"unclosed interval")
    return peak


def envelopes(source,image,layout):
    parts=defaultdict(list)
    for x,p,y in join_model.triples(source):
        parts[p].append((x,y))
    fwd,rev=Counter(),Counter()
    reader=sweep_check.Reader(image)
    reader.take("<8sIQ")
    groups=0
    for p,edges in sorted(parts.items()):
        key,n,a,_,_,b,k=reader.part(5 if layout=="bands" else 6)
        require(p==key and n==len(edges),"predicate shape")
        carry=8*((((n-1)>>k)+63)//64)
        rev[min(o for _,o in edges)]+=carry
        rev[max(o for _,o in edges)+1]-=carry
        height=1<<b
        rows=iter(groupby(edges,itemgetter(0)))
        for start in range(0,a,height):
            groups+=1
            occupied=min(height,a-start)
            values=set()
            size=0
            labels=[]
            for _ in range(occupied):
                x,run=next(rows)
                labels.append(x)
                for _,y in run:
                    values.add(y)
                    size+=1
            if occupied>1 and size.bit_length()+(len(values)-1).bit_length()<=32:
                fwd[labels[0]]+=4*(occupied+size)
                fwd[labels[-1]+1]-=4*(occupied+size)
        require(next(rows,None) is None,"support")
    return groups,overlap(fwd),overlap(rev)


def forecast(source,image,queries,cap,layout):
    info=sweep_check.forecast(source,image,queries,scans.BYTES,layout)
    groups,rows,columns=envelopes(source,image,layout)
    info.update(groups=groups,subject_bound=rows,object_bound=columns)
    runs={}
    for (rank,_,_),result in zip(queries,info["operations"],strict=True):
        if not result or not result["heads"]:
            continue
        order=sweep_check.ORDERS[rank]
        if rank not in runs:
            key=itemgetter(*("spo".index(c) for c in order))
            triples=sorted(join_model.triples(source),key=key)
            runs[rank]=sum(1 for _ in groupby(triples,itemgetter(1)))
            del triples
        forward=order.startswith("s")
        result.update(runs=runs[rank],bound=rows if forward else columns,
                      probes=result["heads"]-result["predicates"] if forward else 0,
                      retired=groups-result["predicates"] if forward else 0)
    return info


EVENTS=("runs","bursts","empty","probes","retired")


def verify(row,expected,cap):
    plan=row["plan"]
    require(row["band_limit"]==cap and row["band_live"]==0 and
            0<=row["band_peak"]<=min(cap,row["band_allocated"]) and
            row["fallback"]==(expected is None),"limit")
    require(row["decoded"]==row["rows"] and row["ns"]>0,"rows")
    if expected is None:
        sweep_check.verify(row,expected,cap)
        return
    require(row["rows"]==expected["rows"] and row["predicates"]==expected["predicates"] and
            row["inspected"]==row["predicates"] and row["heap"]==row["sorted"]-row["band_links"],
            "scan work")
    ref=expected["band"]
    if row["band_refused"]==0:
        require(all(row["band_"+key]==ref[key] for key in sweep_check.FIELDS),"admitted bands")
    else:
        require(cap<scans.BYTES and row["band_fallback"]>ref["fallback"] and
                all(row["band_"+k]<=ref[k] for k in (*sweep_check.FORWARD,*sweep_check.REVERSE)),
                "refused bands")
        if ref["batches"]:
            require(row["band_refused"]+row["band_batches"]==ref["batches"],"forward admission")
    u,c=expected["heads"],expected["tails"]
    active=u>0
    require((row["controls"]>0)==active,"control capacity")
    if plan in ("Turns","Combined") or not active:
        require(not any(row[k] for k in EVENTS),"old reader events")
        pushes=0 if not active else u+c if plan=="Combined" else expected["rows"]
        require(row["heap"]==pushes and row["heads"]==(u if plan=="Combined" else 0)
                and row["tails"]==(c if plan=="Combined" else 0),"control pushes")
        return
    require(row["runs"]==expected["runs"]<=row["bursts"] and
            row["bursts"]+row["empty"]==row["heap"],"predicate runs")
    if plan=="Batch":
        require(row["heap"]==row["runs"] and not any(row[k] for k in ("heads","tails","ties")),
                "eager batches")
    else:
        require(row["heads"]<=u and row["tails"]<=c and
                row["heap"]==row["heads"]+row["tails"] and row["empty"]<=row["tails"],
                "deferred entries")
    release=plan=="Released"
    for key in ("probes","retired"):
        require(row[key]==(expected[key] if release else 0),"released bands")
    if release:
        bound=expected["bound"]
        require(row["band_peak"]<=bound and (cap<bound or row["band_refused"]==0),
                "overlap bound")


def paired(readers):
    old=readers["Turns"]
    if old["fallback"] or not old["heap"]:
        for row in readers.values():
            require(all(row[k]==v for k,v in old.items() if k not in ("plan","ns","times")),
                    "unrelated path changed")
        return
    newer=readers["Released"]
    for key in ("heads","tails","ties","empty","bursts","runs","heap"):
        require(readers["Deferred"][key]==newer[key],"queue order changed by memory")
    complete=[r for r in readers.values() if not r["band_refused"]]
    require(len({(r["read_bytes"]-r["probes"],r["band_writes"],r["buffered"]-r["heap"])
                 for r in complete})<=1,"unexplained local work")
