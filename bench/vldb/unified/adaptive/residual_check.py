"""Compute pending-strip lifetimes from the raw source, before any timed scan."""
from bisect import bisect_right
from collections import Counter
from heapq import heappop, heappush
from operator import itemgetter

import disk_panel
import owner_check
import page_check
from panel import require

ORDERS=((0,1,2),(0,2,1),(1,0,2),(1,2,0),(2,0,1),(2,1,0))
PLANS=("disk","disk_indexed","disk_rectangle","disk_upper","disk_slack","disk_shift")
VERSION="tl-grid-residual-1"
DYNAMIC=("auto","monge","online","rolling")
GENERATED=("unbroken","punctured","scattered","last")
CASES=(*owner_check.CASES,*GENERATED)
MAX=(1<<64)-1
# This explicitly models the pinned 64-bit rustc allocation sizes.
# A different ABI must disclose its own record size and growth rules.
TICKET=40
CELL=88
OLD_HEAD=144
CLOSED=80


def generated(case):
    if case in ("unbroken","punctured"):
        for i in range(4096):
            for p in range(16):
                s=i if case=="unbroken" else i+i//13
                yield s,p,0
    elif case=="scattered":
        for i in range(8192):
            s=i*MAX//8191
            for j in range(3):
                yield s,((i%13)*3+j)*MAX//38,((i*509+j*271)%8192)*MAX//8191
    elif case=="last":
        for i in range(4097):
            yield i,i%5,MAX-i
    else:
        raise ValueError(case)


def fixture(name,source,folder,guard):
    if name not in GENERATED:
        return owner_check.fixture(name,source,folder,guard)
    path=folder/"rows.bin"
    with path.open("xb") as output:
        previous=None
        for row in generated(name):
            require(previous is None or previous<row,"synthetic order")
            output.write(page_check.TRIPLE.pack(*row))
            previous=row
    return path,dict(rows=path.stat().st_size//24,dump_sha256=disk_panel.sha(path))


def capacity(n):
    return 1<<(max(4,n)-1).bit_length()


def activations(leaves,order):
    """Flatten all future directory and leaf activations into one sorted
    sequence. An ancestor with the same lower corner precedes its child."""
    key=itemgetter(*order)
    level=[(key(desc.low),i,0,0) for i,(_,desc) in enumerate(leaves)]
    events=[]
    while len(level)>1:
        events.extend(level)
        next_level=[]
        for j in range(0,len(level),64):
            group=level[j:j+64]
            _,slot,depth,_=group[0]
            low=tuple(map(min,zip(*(event[0] for event in group))))
            next_level.append((low,slot,depth-1,len(group)))
        level=next_level
    _,slot,depth,k=level[0]
    events.append(((0,0,0),slot,depth,k))
    return sorted(events)


def widths(low,high,first,following):
    """Python integer arithmetic models late overflow exactly, including
    complete 64-bit axes. A lone head needs no follower code."""
    if not following:
        return [0]*5
    bases=[h-lo+1 for h,lo in zip(high,low)]
    padded=[1<<(b-1).bit_length() for b in bases]
    def distance(point,sizes):
        value=0
        for x,top,size in zip(point,high,sizes):
            value=value*size+top-x
        return value
    def width(d,adjust=0):
        require(d>=adjust,"impossible continuation")
        return 24 if d>=1<<128 else ((d-adjust).bit_length()+7)//8
    d=distance(first,bases)
    return [24,width(distance(low,bases)),width(d),width(d,following),
            width(distance(first,padded),following)]


def history(leaves,strips,order):
    """Only stalled tails enter a live heap. Directory events come from
    a second, static source. Emit a charge change when a run is born,
    consumed, or an internal node enlarges the frontier."""
    events=activations(leaves,order)
    key=itemgetter(*order)
    gated=[]
    active={}
    cursor=0
    heads=pushes=1
    pending=0
    peak_children=0
    while cursor<len(events) or gated:
        boundary=events[cursor] if cursor<len(events) else None
        opening=not gated or boundary is not None and boundary[:2]<gated[0][:2]
        if opening:
            low,slot,_,children=boundary
            cursor+=1
            if children:
                heads+=children-1
                pushes+=children
                peak_children=max(peak_children,capacity(children)*CLOSED)
                yield heads,pushes,pending,peak_children,None
                continue
            rows=sorted(map(key,strips[slot]))
            offset=0
        else:
            _,slot,offset=heappop(gated)
            rows,allocated=active[slot]
        limit=min(events[cursor][0] if cursor<len(events) else (MAX,)*3,
                  gated[0][0] if gated else (MAX,)*3)
        cut=bisect_right(rows,limit,lo=offset)
        if not opening:
            require(cut>offset,"stalled minimum")
            pending-=cut-offset
        change=None
        if cut==len(rows):
            heads-=1
            if not opening:
                change=(-1,0,allocated)
                del active[slot]
        else:
            if opening:
                pending+=len(rows)-cut
                following=len(rows)-cut-1
                chosen=widths(low,key(leaves[slot][1].high),rows[cut],following)
                allocated=(24*len(rows),*[following*w for w in chosen])
                change=(following,cut,allocated)
                active[slot]=(rows,allocated)
            heappush(gated,(rows[cut],slot,cut))
            pushes+=1
        if opening or change:
            yield heads,pushes,pending,peak_children,change
    require(not active and not heads and not pending,"unfinished continuation")
    yield heads,pushes,pending,peak_children,None


def expected(leaves,strips,order):
    """Aggregate byte and position claims over intervals, keeping the
    maximum of the live total separate from componentwise maxima."""
    require(len(leaves)>1,"a one-strip archive takes the existing bypass")
    count=Counter()
    live=[0]*len(PLANS)
    peak=live.copy()
    queue=live.copy()
    hist=[[0]*25 for _ in PLANS]
    previous=0
    for heads,pushes,pending,children,change in history(leaves,strips,order):
        count["peak_pending_rows"]=max(pending,count["peak_pending_rows"])
        count["peak_heads"]=max(heads,count["peak_heads"])
        count["pushes"]=pushes
        count["peak_children"]=children
        if change:
            n,cut,amount=change
            if n>=0:
                count["waits"]+=1
                count["staged"]+=n+1
                count["blocked_after_prefix"]+=int(cut>0)
                count["live_waits"]+=1
                count["peak_waits"]=max(count["peak_waits"],count["live_waits"])
            else:
                count["live_waits"]-=1
            for i,size in enumerate(amount):
                live[i]+=size if n>=0 else -size
                if n>0 and i:
                    hist[i][size//n]+=n
                    count[i]+=int(size==24*n and i>1)
        slots=capacity(count["peak_heads"])
        if change or slots>previous:
            previous=slots
            for i,size in enumerate(live):
                peak[i]=max(peak[i],size)
                base=(TICKET+CELL if i else OLD_HEAD)*slots
                queue[i]=max(queue[i],base+size)
    require(not any(live) and not count["live_waits"],"last release")
    common={k:count[k] for k in ("peak_pending_rows","peak_heads","pushes","staged")}
    common["direct"]=sum(map(len,strips))-common["staged"]
    plans={"disk":dict(peak_queue_bytes=queue[0])}
    for i,arm in enumerate(PLANS[1:],1):
        total=sum(w*n for w,n in enumerate(hist[i]))
        plans[arm]=dict(peak_queue_bytes=queue[i],hold_active=True,hold_fixed=632,hold_waits=count["waits"],
                        hold_overflow=count[i],hold_widths=hist[i],hold_writes=total,hold_reads=total,
                        hold_peak_payload=peak[i],hold_peak_arena=CELL*previous,
                        hold_peak_heap=TICKET*previous,hold_peak_children=count["peak_children"])
    return dict(common=common,plans=plans,blocked_after_prefix=count["blocked_after_prefix"],
                peak_waits=count["peak_waits"],old_payload=peak[0])


def forecast(raw,leaves,rows,cap,mode,factor):
    with raw.open("rb") as source:
        strips=list(page_check.physical(source,cap,factor) if mode=="fixed" else
                    page_check.adaptive(source,rows,cap,mode,Counter()))
    require(len(strips)==len(leaves) and sum(map(len,strips))==rows,"source coverage")
    return [expected(leaves,strips,order) for order in ORDERS]


def verify(order,plan,e,model):
    predicted=model["plans"][plan]
    require(e["order"]==order,"order")
    for key,value in {**model["common"],**predicted}.items():
        require(e[key]==value,f"{order} {plan} {key}, measured {e[key]} vs predicted {value}")
    if plan=="disk":
        require(not any(k.startswith("hold_") for k in e),"legacy control")
        return
    hist=e["hold_widths"]
    require(len(hist)==25 and all(n>=0 for n in hist) and not any(hist[17:24]),"widths")
    require(sum(hist)+e["hold_waits"]==e["staged"],"head conservation")
    require(e["hold_writes"]==sum(i*n for i,n in enumerate(hist))==e["hold_reads"],"transfers")
    require(0<=model["blocked_after_prefix"]<=e["hold_waits"] and
            0<=model["peak_waits"]<=e["peak_heads"],"activation")
    require(e["hold_fixed"]>0 and e["hold_peak_payload"]<=24*(e["batch"]-1)*model["peak_waits"],"allocation")
    if plan=="disk_indexed":
        require(hist[24]==sum(hist) and not e["hold_overflow"],"raw control")
    else:
        require(e["hold_overflow"]<=hist[24]<=e["batch"]*e["hold_overflow"],"overflow accounting")
