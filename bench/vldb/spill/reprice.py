"""Freeze a byte allowance above the cheapest safe replacement path.

Use the original graph algorithm to obtain each reference path. Enumerate
every alternative of the same length, check the completion score after
each step, and charge its most demanding transition. This does not rely
on the planner's superlevel sets or its closed-form feasibility test.
"""
from functools import lru_cache

from . import checkpoint as ref
from .contraction import CAP, TOTAL, next_step, reach, reader, staged_peak, ring
from .repacking import fail, peak, schedule

HEADER = ref.HEADER

# Each case includes both the old fixed-price arm and a zero allowance.
DESIGN = (
    ("wide",412,258,(270,287,288),("back",),(0,47,48,672,13775,13776,65535)),
    ("wide",412,258,(287,),("front",),(0,47,48,672,13775,13776,65535)),
    ("fan",185,258,(441,444),("back",),(0,48,2495,2496,65535)),
    ("fan",185,297,(402,),("back",),(0,48,2495,2496,65535)),
    ("fan",185,298,(402,),("back",),(0,48,2495,2496,65535)),
    ("fan",185,299,(399,),("back",),(0,48,2447,2448,65535)),
    ("compressed",256,258,(435,438),("front","back"),(0,48,2447,2448,65535)),
    ("compressed",256,296,(219,),("back",),(0,48,2447,2448,65535)),
    ("step",48,258,(504,528,540),("back",),(0,48,4799,4800,65535)),
    ("via",185,399,(249,300),("back",),(0,48,1152,65535)),
)


def cases():
    for profile,n,m,tails,orders,allowances in DESIGN:
        for late in tails:
            for order in orders:
                yield (profile,n,m,late,order),allowances


def arms(profile,late,order,allowances):
    yield "hold"
    for size in allowances:
        yield f"pay{size}"
    if profile=="via":
        yield "weak"
    if order!="back" or (profile,late) not in {
            ("wide",287),("compressed",219),("step",528),("via",249)}:
        return
    for policy in ("hold","pay65535","weak") if profile=="via" else ("hold","pay65535"):
        for at in ("first","second") if profile in ("step","via") else ("first",):
            for array in ("rows","tags"):
                yield f"{policy}_fail_{array}_{at}"


def source(profile,n,m):
    if profile!="step":
        return ref.source(profile,n,m)
    # A shorter first build changes the first stage's largest safe jump.
    count = 44
    narrow = sum(4 if i<32 else 8 for i in range(count))
    table = ring(count)+narrow
    reserve = table+reader(TOTAL-table)
    shadow = TOTAL-ring(count)-24*count
    net = TOTAL-ring(n)-24*n
    start = 40+2*(CAP//8+48)+32
    high, admitted, slots = max(start,40+reserve), start+reserve, 0
    while slots<m:
        nxt = next_step(slots,TOTAL-reserve,shadow-reader(shadow),net)
        price = staged_peak(slots,nxt)
        if price>TOTAL-reserve:
            raise ValueError("first pair does not fit")
        high = max(high,40+reserve+price)
        admitted += price-72*slots
        slots = nxt
    return slots,net,high,admitted,narrow


def records(profile,n,late,order):
    if profile!="step":
        return ref.records(profile,n,late,order)
    if late%12 or order!="back":
        raise ValueError("incorrect probe order")
    return [(0,8)]*(n-late//12)+[(12,8)]*(late//12)


@lru_cache(maxsize=None)
def candidates(m,a,n,net,weak):
    original = schedule("double_credit",m,a,n,net)
    if not original or not reach(net,a):
        raise ValueError("no affordable original path")
    q = m+n*n
    domain = range(m,min(net//72,2*a,q)+1)
    def score(c):
        return min(q,reach(net,c))
    targets = [v for v in domain if score(v)>=score(original[-1])]
    if len(original)==1:
        paths = ((v,) for v in targets)
    else:
        guard = score(a if weak else original[0])
        pivots = [z for z in domain if score(z)>=guard]
        paths = ((z,v) for z in pivots for v in targets)
    choices = []
    for path in paths:
        edges = tuple(zip((a,*path),path))
        if any(peak(m,x,y,True)>TOTAL for x,y in edges):
            continue
        # Try every valid prefix against actual charged transitions.
        keep = ref.maximum(m,a,path)
        choices.append((keep,-sum(path),path))
    if not choices:
        raise ValueError("no robust alternative")
    return original,choices


def choose(m,a,n,net,mode):
    name = mode.split("_")[0]
    initial,choices = candidates(m,a,n,net,name=="weak")
    if name=="hold":
        return ref.maximum(m,a,initial),initial
    extra = 65535 if name=="weak" else int(name.removeprefix("pay"))
    budget = 48*sum(initial)+extra
    keep,_,path = max(c for c in choices if -48*c[1]<=budget)
    return keep,path


def predict(profile,n,m,late,order,mode):
    slots,net,high,admitted,narrow = source(profile,n,m)
    keep,path = choose(m,slots,n,net,mode)
    build = 3616 if profile=="compressed" else 32*n
    work = records(profile,n,late,order)
    spill = 2*narrow+build+sum(s for _,s in work)
    packed = int(build<=n*24)
    table = TOTAL-net
    window = reader(net-72*slots)
    admitted += table+window
    high = max(high,40+table+window+slots*72)
    over,_,_ = ref.checkpoint(work,slots-m)
    trial = ref.read(work,build,0,min(n,over+1),window-128)
    if over==n:
        return ("ok",m+late,high,spill,0,0,0,0,1+packed,1-packed,narrow+packed*build,
                0,0,0,0,admitted,0,1,0,0,*trial,0,0,0,0,0,0,0)
    record,offset,rank = ref.checkpoint(work,keep-m)
    discarded = slots-keep
    requested = committed = failed = 0
    for step,y in enumerate(path,1):
        cost = peak(keep,slots,y,True)
        if cost>TOTAL:
            raise ValueError("unaffordable plan")
        requested += 48*y
        high = max(high,40+cost)
        admitted += cost-72*slots
        if fail(mode,step):
            failed = 48*y
            break
        committed += 48*y
        slots = y
    reserve = reader(net-72*slots)
    fixed = 40+table+reserve
    admitted += table+reserve
    high = max(high,fixed+72*slots)
    limit = refused = unwound = 0
    while slots<m+late:
        nxt = next_step(slots,CAP-fixed)
        cost = staged_peak(slots,nxt)
        if cost>CAP-fixed:
            limit = 1
            refused = cost-72*slots
            unwound = fixed+72*slots
            break
        admitted += cost-72*slots
        high = max(high,fixed+cost)
        slots = nxt
    stop = min(n,ref.checkpoint(work,slots-m)[0]+1)
    replay = ref.read(work,build,record,stop,reserve-128)
    return ("limit" if limit else "ok",0 if limit else m+late,high,spill,limit*spill,
            limit,refused,unwound,1+2*packed,2*(1-packed),narrow+2*packed*build,
            requested,committed,0,failed,admitted,path[0]*48,1,1,discarded,
            *trial,*replay,keep-m,record,offset,rank)


def forecast():
    for case,allowances in cases():
        profile,_,_,late,order = case
        for mode in arms(profile,late,order,allowances):
            yield *case,mode,*predict(*case,mode)


if __name__=="__main__":
    print(*HEADER,sep="\t")
    for row in forecast():
        print(*row,sep="\t")
