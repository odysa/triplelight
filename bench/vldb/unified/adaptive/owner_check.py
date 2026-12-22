"""Predict dynamic endpoint masks from neighboring values of raw predicate supports."""
from collections import defaultdict
from itertools import groupby
from operator import itemgetter

from disk_panel import sha
import frontier_check
import join_model
from panel import require
import sweep_check
import sweep_panel as scans

VERSION="tl-ordered-mask-1"
SETTINGS={"Direct1024":(1024,False),"Owner64":(64,True),
          "Owner1024":(1024,True),"Owner4096":(4096,True)}
PLANS=("Combined",*SETTINGS)
PROOF="windows"
CASES=(*frontier_check.CASES,"skew","many","capacity","distant","boundary")
BUDGETS=(0,scans.BYTES)
EVENTS=("followers","cells","clusters","rows","advances","reads","writes","bytes","fixed","refused")
CAP=1<<20


def generated(name):
    hi=(1<<64)-1
    if name=="skew":
        for x in range(440320):
            yield x,0,x//128
            if not x%2:
                yield x,1+((x//2)*73)%7776,32768+(x*73)%65413
    elif name in ("many","capacity"):
        count=7777 if name=="many" else 16385
        for x in range(8):
            for p in range(count):
                yield x,p,(x+p)%17
    elif name=="distant":
        for i in range(65536):
            yield i<<48,i%127,hi-(i<<47)
    elif name=="boundary":
        for v in [0,1,63,64,65,1023,1024,4095,4096,hi-4096,hi-1,hi]:
            for p in range(193):
                if (p+v)%7:
                    yield v,p,hi-v
    else:
        raise ValueError("unregistered case")


def fixture(case,source,folder,guard):
    if case in frontier_check.CASES:
        return frontier_check.fixture(case,source,folder,guard)
    path=folder/"rows.bin"
    with path.open("xb",buffering=1<<20) as output:
        prior=None
        for row in generated(case):
            require(prior is None or prior<row,"non-strict synthetic order")
            output.write(scans.TRIPLE.pack(*row))
            prior=row
    return path,dict(rows=path.stat().st_size//24,dump_sha256=sha(path))


def supports(source,side):
    """One event per distinct (first ID, predicate), with its adjacent IDs."""
    endpoints=defaultdict(set)
    for row in join_model.triples(source):
        endpoints[row[1]].add(row[side])
    count=len(endpoints)
    events=[]
    for i,p in enumerate(sorted(endpoints)):
        values=sorted(endpoints.pop(p))
        events.extend((x,i,values[j-1] if j else None,values[j+1] if j+1<len(values) else None)
                      for j,x in enumerate(values))
    events.sort()
    return count,events


def occupation(events,width):
    """Each same-window transition u to v reserves a row at v. On
    detaching its last group, a later row is live if a transition
    strictly crosses v or another lane at v has already advanced."""
    followers=cells=clusters=rows=crosses=early=0
    farthest=0
    for x,active in groupby(events,itemgetter(0)):
        prior=penultimate=earliest=None
        reach=farthest
        for _,i,before,after in active:
            if after is not None and after//width==x//width:
                if earliest is None:
                    earliest=i
                reach=max(reach,after)
            if before is None or before//width!=x//width:
                continue
            followers+=1
            if prior is None or i//64!=prior//64:
                penultimate=prior
                cells+=1
            if prior is None or i//4096!=prior//4096:
                clusters+=1
            prior=i
        if prior is not None:
            rows+=1
            if farthest>x:
                crosses+=1
            elif earliest is not None and penultimate is not None and earliest<=penultimate:
                early+=1
        farthest=reach
    return followers,cells,clusters,rows,crosses,early

def predicted(lanes,events,width,compact,middle):
    g=(lanes+63)//64
    z=(g+63)//64
    upper=int(z>1)
    membership=width*g+8*lanes if compact else 8*width*g
    size=membership+8*width*(z+upper)+width//8
    if z>64 or size>CAP:
        return {"refused":True}
    f,c,j,r,crosses,early=events
    a=crosses+(early if middle else 0)
    reads=8*(2*f+c+2*r+a+upper*(j+c))+int(compact)*f
    writes=size+8*(f+2*c+2*r+upper*2*j)+int(compact)*c
    return dict(followers=f,cells=c,clusters=j,rows=r,advances=a,
                reads=reads,writes=writes,bytes=size)


def forecast(source,image,queries,cap,layout):
    result=sweep_check.forecast(source,image,queries,cap,layout)
    for side in (0,2):
        rank=0 if side==0 else 4
        operations=[(k,event) for (k,_,_),event in zip(queries,result["operations"],strict=True)
                    if k in (rank,rank+1) and event and event["heads"]]
        if not operations:
            continue
        lanes,raw=supports(source,side)
        census={w:occupation(raw,w) for w in (64,1024,4096)}
        for k,request in operations:
            require(request["heads"]==len(raw) and request["predicates"]==lanes,"support")
            middle=sweep_check.ORDERS[k][1]=="p"
            request["windows"]={p:predicted(lanes,census[w],w,compact,middle)
                                for p,(w,compact) in SETTINGS.items()}
        del raw
    return result


def verify(row,expected,cap):
    stats=(expected or {}).get("windows",{}).get(row["plan"],{})
    require(all(row["win_"+key]==stats.get(key,0) for key in EVENTS if key!="fixed"),
            "window work")
    require((row["win_fixed"]>0)==bool(stats.get("bytes")),"window controls")
    virtual=dict(row,plan="Combined",heads=row["heads"]+row["win_followers"],
                 heap=row["heap"]+row["win_followers"])
    sweep_check.verify(virtual,expected,cap)


def paired(readers):
    """Only the outer queue changes. Even the sequence of band admissions stays fixed."""
    old=readers["Combined"]
    different={"plan","times","heads","heap","controls","read_bytes",*("win_"+k for k in EVENTS)}
    for r in readers.values():
        require(all(r[k]==v for k,v in old.items() if k not in different),"changed local traversal")
        require(r["controls"]==old["controls"]+r["win_bytes"] and
                r["read_bytes"]==old["read_bytes"]+r["win_reads"],"charge")
    direct,owner=readers["Direct1024"],readers["Owner1024"]
    if not direct["win_refused"] and not owner["win_refused"]:
        require(all(direct["win_"+k]==owner["win_"+k] for k in EVENTS[:5]),"owner changed order")
