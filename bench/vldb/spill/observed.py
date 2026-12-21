"""Register online restart pricing against hindsight over every covered pair.

The objective uses encoded probe bytes and replacement header bytes only.
The oracle enumerates feasible paths and all candidate protected lengths.
Observation counters are separate predictions and never choose the oracle.
"""
from . import reprice as base

ref = base.ref
OBS = ("positions","evaluations","selections","certificates")
HEADER = (*base.HEADER,*OBS)
MODES = ("hold","pay65535","value1","value8","value32","value128","all1","all128")
GAP = ("hold","pay672","bounded1")


def cases():
    for case,_ in base.cases():
        yield case,MODES
    for m,late,gaps in [(258,258,(14,30,31)),(296,219,(1,)),(296,216,(2,))]:
        for gap in gaps:
            yield ("compressed",256,m,late,f"gap{gap}"),MODES
    # Only the location of a 125-record miss block varies.
    for gap in range(1,16):
        yield ("wide",412,258,287,f"gap{gap}"),GAP


def records(profile,n,late,order):
    if not order.startswith("gap"):
        return base.records(profile,n,late,order)
    work = base.records(profile,n,late,"front")
    cut = int(order[3:])
    filled = sum(v>0 for v,_ in work)
    if not 0<cut<filled:
        raise ValueError("gap must be internal")
    return work[:cut]+work[filled:]+work[cut:filled]


def options(m,a,n,net,work,allowance):
    initial,paths = base.candidates(m,a,n,net,False)
    cost = 48*sum(initial)
    allowed = [(k,-48*c-cost) for k,c,_ in paths if -48*c<=cost+allowance]
    lo = max(k for k,c in allowed if c==0)
    hi = max(k for k,_ in allowed)
    for r in range(lo,hi+1):
        pivot = min(c for k,c in allowed if k>=r)
        record,offset,rank = ref.checkpoint(work,r-m)
        yield r,pivot,record,offset,rank


def optimum(points,value):
    # All potential prefix positions are visible on overflow. Prefer
    # the first protected count on a tie, even in a price plateau.
    return max(points,key=lambda p:(value*p[3]-p[1],-p[0]))


def observations(work,points,value,group):
    if len(points)<2:
        return 0,0,0,0
    length = sum(size for _,size in work)
    best = None
    visits = prices = wins = stops = 0
    for r,extra,record,offset,rank in points:
        if record==len(work):
            break  # The trial completed. No next observation exists.
        visits += 1
        if group and visits>1 and rank:
            continue
        prices += 1
        reward = value*offset-extra
        if best is None or reward>best:
            best = reward
            wins += 1
        if group and r<points[-1][0] and value*length-extra<=best:
            stops += 1
            break
    return visits,prices,wins,stops


def predict(profile,n,m,late,order,mode):
    reference = "front" if order.startswith("gap") else order
    if mode in ("hold","pay65535","pay672"):
        static = mode
        counters = (0,0,0,0)
    else:
        static = None
        value = int(mode.removeprefix("value").removeprefix("bounded").removeprefix("all"))
    work = records(profile,n,late,order)
    slots,net,*_ = base.source(profile,n,m)
    over,_,_ = ref.checkpoint(work,slots-m)
    if static is None:
        allowance = 672 if mode=="bounded1" else 65535
        points = list(options(m,slots,n,net,work,allowance))
        counters = observations(work,points,value,not mode.startswith("all"))
        if over==n:
            static = "hold"
        else:
            keep,extra,*_ = optimum(points,value)
            static = f"pay{extra}"
            # In this panel all selected observations end at the
            # largest retained count supported by their chosen bill.
            if base.choose(m,slots,n,net,static)[0]!=keep:
                raise ValueError("interior of a price plateau")
    result = dict(zip(base.HEADER[6:],base.predict(profile,n,m,late,reference,static),strict=True))
    if over<n:
        # Changing a gap location preserves file lengths and the
        # transition sequence. Recompute both physical read prefixes.
        keep,path = base.choose(m,slots,n,net,static)
        record,offset,rank = ref.checkpoint(work,keep-m)
        result.update(skipped_records=record,skipped_bytes=offset,within_probe=rank)
        build = 3616 if profile=="compressed" else 32*n
        limit = base.reach(net,path[-1])
        stop = min(n,ref.checkpoint(work,limit-m)[0]+1)
        for tag,first,end,cap in (("trial",0,over+1,slots),("replay",record,stop,path[-1])):
            buffer = base.reader(net-72*cap)-128
            for name,count in zip(("records","consumed","fetched"),
                                  ref.read(work,build,first,end,buffer),strict=True):
                result[f"{tag}_{name}"] = count
    return (*result.values(),*counters)


def forecast():
    for case,policies in cases():
        for mode in policies:
            yield *case,mode,*predict(*case,mode)


if __name__=="__main__":
    print(*HEADER,sep="\t")
    for row in forecast():
        print(*row,sep="\t")
