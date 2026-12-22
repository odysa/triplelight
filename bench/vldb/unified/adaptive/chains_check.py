"""Predict chain arrivals and reusable ordering state from exact lane supports."""
from collections import defaultdict
from operator import itemgetter

from disk_panel import sha
import join_model
import owner_check as owners
from panel import require
import sweep_check
import sweep_panel as scans

VERSION="tl-ordered-chains-1"
SETTINGS={"Replay1024":(1024,False,True),"Chain1024":(1024,False,False),
          "Cached1024":(1024,True,False),"Cached4096":(4096,True,False)}
PLANS=("Combined","Owner1024",*SETTINGS)
PROOF="chains"
CASES=(*owners.CASES,"unordered","reverse","crossing")
BUDGETS=owners.BUDGETS
EVENTS=(*owners.EVENTS,"cached","cached_rows","rebuilt","replayed")


def generated(case):
    if case=="unordered":
        for x in range(512):
            for p in range(257):
                yield x,p,(197*p+x)%257
    elif case=="reverse":
        for x in range(512):
            for p in range(257):
                yield x,p,256-p
    elif case=="crossing":
        for part in range(32):
            base=part*1024
            for j in range(257):
                yield base+j,(j*41)%257,base+2*j
            for j in range(257):
                yield base+766+j,((256-j)*41)%257,base+2*j+1
    else:
        raise ValueError("unregistered case")


def fixture(case,source,folder,guard):
    if case in owners.CASES:
        return owners.fixture(case,source,folder,guard)
    path=folder/"rows.bin"
    with path.open("xb",buffering=1<<20) as output:
        prior=None
        for row in generated(case):
            require(prior is None or prior<row,"non-strict synthetic order")
            output.write(scans.TRIPLE.pack(*row))
            prior=row
    return path,dict(rows=path.stat().st_size//24,dump_sha256=sha(path))


def next_support(source,side):
    """Tuple of previous endpoint, lane, last emitted tail there and successor."""
    labels=defaultdict(dict)
    for row in join_model.triples(source):
        axis=labels[row[1]]
        x,y=row[side],row[2-side]
        axis[x]=max(axis.get(x,0),y)
    transitions=[]
    for i,p in enumerate(sorted(labels)):
        previous=None
        for x,last in sorted(labels.pop(p).items()):
            if previous:
                u,tail=previous
                transitions.append((u,i,tail,x))
            previous=x,last
    return transitions


def disorder(order):
    low=high=order[0]
    for i in order[1:]:
        if low<i<high:
            return True
        low=min(low,i)
        high=max(high,i)
    return False


def arrivals(transitions,width):
    """A scalar row opens at the first event from u exactly when
    no earlier transition reaches strictly beyond u."""
    groups=defaultdict(list)
    cached=set()
    reach=0
    for u,i,_,v in transitions:
        if u//width!=v//width:
            continue
        if reach<=u:
            cached.add(v)
        reach=max(reach,v)
        groups[v].append(i)
    return groups,cached


def advances(transitions,width,groups,cached):
    """An occupancy refresh requires another pending non-scalar row."""
    reach=count=pos=0
    for x in sorted(groups.keys()-cached):
        while pos<len(transitions) and transitions[pos][0]<x:
            u,_,_,v=transitions[pos]
            if u//width==v//width and v not in cached:
                reach=max(reach,v)
            pos+=1
        count+=int(reach>x)
    return count


def predict(lanes,transitions,width,cache,replay):
    g=(lanes+63)//64
    z=(g+63)//64
    size=8*(width+g+z)+width//8
    if z>64 or size>owners.CAP:
        return {"refused":True}
    groups,held=arrivals(transitions,width)
    if not cache:
        held.clear()
    f=sum(map(len,groups.values()))
    x=len(groups)
    h=sum(len(groups[k]) for k in held)
    r=len(held)
    rebuilt=cells=clusters=reordered=0
    for order in groups.values():
        if replay or disorder(order):
            rebuilt+=1
            reordered+=len(order)
            cells+=len({i//64 for i in order})
            clusters+=len({i//4096 for i in order})
    a=advances(transitions,width,groups,held)
    both=8*(f-h+3*(x-r)+reordered+3*cells)+8*(f-x)
    return dict(followers=f,cells=cells,clusters=clusters,rows=x,advances=a,bytes=size,
                reads=both+8*a,writes=both+size+4*lanes,cached=h,cached_rows=r,
                rebuilt=rebuilt,replayed=reordered)

def forecast(source,image,queries,cap,layout):
    result=sweep_check.forecast(source,image,queries,cap,layout)
    for side,first in [(0,0),(2,4)]:
        operations=[(k,event) for (k,_,_),event in zip(queries,result["operations"],strict=True)
                    if k in (first,first+1) and event and event["heads"]]
        if not operations:
            continue
        k,raw=owners.supports(source,side)
        occupied=owners.occupation(raw,1024)
        heads=len(raw)
        del raw
        transitions=next_support(source,side)
        require(heads==k+len(transitions),"support transitions")
        for rank in (first,first+1):
            middle=sweep_check.ORDERS[rank][1]=="p"
            transitions.sort(key=None if middle else itemgetter(0,2,1))
            evidence={"Owner1024":owners.predicted(k,occupied,1024,True,middle)}
            for plan,(width,cache,replay) in SETTINGS.items():
                evidence[plan]=predict(k,transitions,width,cache,replay)
            for r,request in operations:
                if r==rank:
                    require(request["heads"]==heads and request["predicates"]==k,"support")
                    request["windows"]=evidence
        del transitions
    return result


def verify(row,expected,cap):
    stats=(expected or {}).get("windows",{}).get(row["plan"],{})
    require(all(row["win_"+key]==stats.get(key,0) for key in EVENTS if key!="fixed"),
            "chain accounting")
    old=dict(row,sorted=row["sorted"]-row["win_replayed"])
    owners.verify(old,expected,cap)


def paired(readers):
    old=readers["Combined"]
    different={"plan","times","heads","heap","controls","read_bytes","sorted","buffered",
               *("win_"+k for k in EVENTS)}
    for row in readers.values():
        require(all(row[k]==v for k,v in old.items() if k not in different),"changed traversal")
        require(row["controls"]==old["controls"]+row["win_bytes"] and
                row["read_bytes"]==old["read_bytes"]+row["win_reads"],"charge")
        require(all(row[k]==old[k]+row["win_replayed"] for k in ("sorted","buffered")),
                "hidden ordering work")
    forced=readers["Replay1024"]
    direct=readers["Chain1024"]
    cached=readers["Cached1024"]
    require(forced["win_replayed"]==forced["win_followers"] and
            forced["win_rebuilt"]==forced["win_rows"],"forced rebuild")
    require(all(direct["win_"+k]==cached["win_"+k] for k in
                ("followers","rows","replayed","rebuilt","cells","clusters","bytes")),
            "cache changed row order")
    require(cached["win_reads"]<=direct["win_reads"]<=forced["win_reads"] and
            cached["win_writes"]<=direct["win_writes"]<=forced["win_writes"],"unexplained work")
