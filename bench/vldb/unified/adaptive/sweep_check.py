"""Count band work from raw pairs, header widths and support collisions."""
from collections import Counter,defaultdict
from itertools import groupby
import struct

import join_model
from panel import require

PLANS=("Current","Ranks","Turns","Combined")
FORWARD=("direct","batches","links","oversized")
REVERSE=("bits","segments","steps","changes","crossed")
FIELDS=(*FORWARD,*REVERSE,"refused","fallback")
ORDERS=("spo","sop","pso","pos","osp","ops")


class Reader:
    """Only metadata. The independent sorted comparison checks every emitted row."""
    def __init__(self,image):
        self.data=image.read_bytes()
        self.at=0

    def take(self,fmt):
        v=struct.unpack_from(fmt,self.data,self.at)
        self.at+=struct.calcsize(fmt)
        return v

    def packed(self):
        n,w=self.take("<IB")
        require(w<=64,"packed width")
        self.at+=8*((n*w+63)//64)
        return n

    def part(self,expected):
        p,n=self.take("<QI")
        self.take("<Q")
        rows=self.packed()
        self.take("<Q")
        cols=self.packed()
        kind,b=self.take("<BB")
        require(kind==expected and b<=10 and 0<max(rows,cols)<=n,"bands")
        groups=(rows+(1<<b)-1)>>b
        require(self.packed()==groups and self.packed()==groups and self.packed()==cols,"ends")
        tags=self.packed()
        require(self.packed()==tags and cols<=tags<=n,"targets and routes")
        if kind==6:
            k,=self.take("<B")
            require(k<=(n-1).bit_length() and self.packed()==(n-1)>>k,"anchors")
        else:
            k=0
        words=(n+63)//64
        require(self.packed()==words,"terminals")
        self.at+=8*words*(1+b)
        return p,n,rows,cols,tags,b,k


def census(edges,dims,b,k,cap):
    """Recreate band occupancy and the exact sequence of high-part changes."""
    n=len(edges)
    fwd,rev=Counter(),Counter()
    width=1<<b
    boundaries=(n-1)>>k
    if not cap and boundaries:
        rev.update(refused=1,fallback=dims[1])
    else:
        rev.update(bits=boundaries)
    start=0
    rows=iter(groupby(edges,lambda r:r[0]))
    segments=0
    for begin in range(0,dims[0],width):
        height=min(width,dims[0]-begin)
        freq=Counter()
        for _ in range(height):
            _,run=next(rows)
            freq.update(y for _,y in run)
        span=sum(freq.values())
        length=len(freq)
        segments+=length
        if height==1:
            fwd.update(direct=1)
        elif span.bit_length()+(length-1).bit_length()>32:
            fwd.update(oversized=1,fallback=height)
        elif not cap:
            fwd.update(refused=1,fallback=height)
        else:
            fwd.update(links=span,batches=1)
        stop=start+span
        if not rev["fallback"]:
            rev["segments"]+=length
            if (stop-1)>>k!=start>>k:
                rev["steps"]+=length
                pos=start
                for y in sorted(freq):
                    after=pos+freq[y]
                    advance=(after>>k)-(pos>>k)
                    if advance and after!=stop:
                        rev["changes"]+=1
                        rev["crossed"]+=advance
                    pos=after
                require(pos==stop,"segment stop")
        start=stop
    require(next(rows,None) is None and start==n and rev["crossed"]<=boundaries,"band partition")
    return segments,fwd,rev


def coverage(parts,side):
    """One outer rank per predicate owning an endpoint. Count only competing tails."""
    support=Counter()
    for edges in parts.values():
        support.update({e[side] for e in edges})
    contested={x for x,degree in support.items() if degree>1}
    extra=sum(e[side] in contested for edges in parts.values() for e in edges)
    return dict(heads=sum(support.values()),ties=len(contested),tails=extra)


def forecast(source,image,queries,cap,layout):
    reader=Reader(image)
    magic,columns,n=reader.take("<8sIQ")
    require(magic==b"TLTILE01" and (cap==0 or cap>=16*n),"unregistered scratch regime")
    edges=defaultdict(list)
    for x,p,y in join_model.triples(source):
        edges[p].append((x,y))
    require(len(edges)==columns and sum(map(len,edges.values()))==n,"predicate support")
    totals=[Counter(),Counter()]
    cuts={}
    widths=Counter()
    for p,rows in sorted(edges.items()):
        key,m,a,c,t,b,k=reader.part(5 if layout=="bands" else 6)
        dims=tuple(len({e[i] for e in rows}) for i in (0,1))
        require((key,m,a,c)==(p,len(rows),*dims),"part shape")
        require(layout not in ("wide","one") or b==(10 if layout=="wide" else 0),"fixed width")
        tags,fwd,rev=census(rows,dims,b,k,cap)
        require(tags==t,"stored tag count")
        cuts[p]=(fwd,rev)
        widths[b]+=m
        totals[0].update(fwd)
        totals[1].update(rev)
    require(reader.at+8==len(reader.data),"unexpected payload")
    queue=[coverage(edges,i) for i in range(2)]
    operations=[]
    for rank,fixed,value in queries:
        order=ORDERS[rank]
        if fixed and order[0]!="p":
            operations.append(None)
            continue
        side=int(order.replace("p","")[0]=="o")
        multi=columns>1 and order[0]!="p"
        events=cuts[value][side] if fixed else totals[side]
        heads=queue[side]["heads"] if multi else 0
        tails=queue[side]["tails"] if multi and order[2]=="p" else 0
        ties=queue[side]["ties"] if tails else 0
        size=len(edges[value]) if fixed else n
        operations.append(dict(rows=size,predicates=1 if fixed else columns,heads=heads,tails=tails,ties=ties,
                               ranks=queue[side]["heads"],band={k:events[k] for k in FIELDS}))
    return dict(widths={str(b):m for b,m in sorted(widths.items())},queue=queue,operations=operations)


def verify(step,expected,cap):
    require(step["band_limit"]==cap and step["band_live"]==0 and
            0<=step["band_peak"]<=min(cap,step["band_allocated"]) and
            step["fallback"]==(expected is None),"scratch limit or fallback")
    require(step["decoded"]==step["rows"] and step["ns"]>0 and step["read_bytes"]>=0,"emission")
    if expected is None:
        require(not any(step["band_"+k] for k in FIELDS),"unsupported projection")
        return
    plan=step["plan"]
    require(step["predicates"]==expected["predicates"] and step["rows"]==expected["rows"],"shape")
    groups=plan in ("Ranks","Combined") and expected["heads"]>0
    turns=plan in ("Turns","Combined")
    wanted=expected["band"] if turns else {"fallback":expected["ranks"] if groups else 0}
    require(all(step["band_"+k]==wanted.get(k,0) for k in FIELDS),"band work")
    require(all(step[k]==(expected[k] if groups else 0) for k in ("heads","tails","ties")),"ties")
    if groups:
        pushes=expected["heads"]+expected["tails"]
    else:
        pushes=expected["rows"] if expected["heads"] else 0
    require(pushes==step["heap"]==step["sorted"]-step["band_links"],"heap work")
    require(step["inspected"]==(0 if plan=="Current" else step["predicates"]),"eligibility reads")
    require((pushes>0)==bool(step["controls"]),"missing control storage")
    require(step["band_crossed"]<=step["band_bits"] and step["band_changes"]<=step["band_crossed"]
            and step["band_steps"]<=step["band_segments"],"counter updates")


def paired(readers):
    """Only the queue schedule changes between the two levels of the experiment."""
    for baseline,levels in [("Current","Ranks"),("Turns","Combined")]:
        old,new=readers[baseline],readers[levels]
        require(old["read_bytes"]-old["inspected"]==new["read_bytes"]-new["inspected"]
                and old["buffered"]-old["heap"]==new["buffered"]-new["heap"] and
                old["band_writes"]==new["band_writes"],"unexplained local change")
    if readers["Current"]["fallback"]:
        reference=readers["Current"]
        for other in readers.values():
            require(all(other[k]==reference[k] for k in reference if k not in ("plan","ns","times")),
                    "changed ordinary fallback")
