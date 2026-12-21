"""Register byte and ordinal checkpoints for a replay with the same path.

The oracle enumerates every possible retained prefix before reading
the probe. Later it counts successful pairs within each actual record
to locate the first uncovered mapping, independent of key hashing.
"""
from functools import lru_cache

from . import tentative as prior
from .contraction import CAP, TOTAL, next_step, reach, reader, staged_peak

MODES = ("restart", "seek", "hold")
EXTRA = ("kept","skipped_records","skipped_bytes","within_probe")
HEADER = (*prior.HEADER,*EXTRA)
FRESH = (
    ("terminal",256,513,(36,),("back",)),
    ("single",440,270,(258,259,260),("back",)),
    ("single",412,420,(109,125,126),("back",)),
    ("single",120,170,(87,),("front","back")),
    ("compressed",256,258,(258,435,438),("front","inside","back")),
    ("compressed",256,296,(219,399,402),("back",)),
    ("compressed",256,295,(222,),("back",)),
)


def cases():
    yield from prior.cases()
    for profile,n,m,tails,orders in FRESH:
        for late in tails:
            for order in orders:
                yield profile,n,m,late,order


def arms(profile,n,m,late,order):
    if order=="back" and (profile,n,m,late) in {
            ("single",440,270,259), ("compressed",256,258,258), ("via",185,399,300)}:
        return (*MODES,"hold_fail_rows_first","hold_fail_tags_first",
                *(("hold_fail_rows_second","hold_fail_tags_second") if profile=="via" else ()))
    return MODES


def source(profile,n,m):
    return prior.prefix("shifted" if profile=="compressed" else profile,n,m)


def records(profile,n,late,order):
    fan = {"via":3,"fan":3,"price":3,"small":4,"compressed":3,"terminal":36}.get(profile,1)
    if late%fan:
        raise ValueError("not a whole number of probes")
    hits = [(fan,8)]*(late//fan)
    misses = []
    for i in range(n-len(hits)):
        if profile=="shifted":
            size = 28 if i < 120+4*late else 24
        elif profile=="compressed":
            size = 28 if i%2 else 24
        else:
            size = 8
        misses.append((0,size))
    if order=="back":
        return (hits+misses)[::-1]
    if order=="inside":
        cut = len(misses)//2
        return misses[:cut]+hits+misses[cut:]
    return hits+misses


@lru_cache(maxsize=None)
def maximum(m,a,path):
    # Explicitly try every prefix length and charge each overlap.
    def possible(r):
        for x,y in zip((a,*path),path):
            if y<r or prior.base.peak(r,x,y,True)>TOTAL:
                return False
        return True
    return max(r for r in range(m,a+1) if possible(r))


def checkpoint(work, matched):
    # Position of the first missing output as a probe record, offset,
    # and rank among compatible build partners within that record.
    offset = 0
    for i,(hits,size) in enumerate(work):
        if matched<hits:
            return i,offset,matched
        offset += size
        matched -= hits
    return len(work), offset, 0


def read(work,build,first,stop,buffer):
    total = sum(size for _,size in work[first:])
    consumed = sum(size for _,size in work[first:stop])
    fetched = min(total,((consumed+buffer-1)//buffer)*buffer)
    return len(work)+stop-first, build+consumed, build+fetched


def predict(profile,n,m,late,order,mode):
    slots, net, high, admitted, narrow = source(profile,n,m)
    path = prior.base.schedule("double_credit",m,slots,n,net)
    if not path or not reach(net,slots) or prior.base.peak(m,slots,path[0],True)>TOTAL:
        if any(profile==name for name,*_ in FRESH):
            raise ValueError("fresh case cannot start a trial")
        return (*prior.predict(profile,n,m,late,order,"tentative"),0,0,0,0)
    build = 3616 if profile=="compressed" else prior.files(profile,n)[0]
    work = records(profile,n,late,order)
    spill = 2*narrow+build+sum(s for _,s in work)
    packed = int(build<=n*24)
    table = TOTAL-net
    window = reader(net-72*slots)
    admitted += table+window
    high = max(high,40+table+window+slots*72)
    first_over,_,_ = checkpoint(work,slots-m)
    trial = read(work,build,0,min(n,first_over+1),window-128)
    if first_over==n:
        return ("ok",m+late,high,spill,0,0,0,0,1+packed,1-packed,narrow+packed*build,
                0,0,0,0,admitted,0,1,0,0,*trial,0,0,0,0,0,0,0)
    keep = maximum(m,slots,path) if mode.startswith("hold") else m
    first,skip,rank = checkpoint(work,keep-m) if mode!="restart" else (0,0,0)
    discarded = slots-keep
    requested = committed = failed = 0
    for number,y in enumerate(path,1):
        requested += 48*y
        price = prior.base.peak(keep,slots,y,True)
        if price>TOTAL:
            raise ValueError("the fixed path no longer fits")
        high = max(high, 40+price)
        admitted += price-72*slots
        if prior.base.fail(mode,number):
            failed = 48*y
            break
        committed += 48*y
        slots = y
    reserve = reader(net-72*slots)
    fixed = 40+table+reserve
    admitted += table+reserve
    high = max(high,fixed+72*slots)
    status = "ok"
    refused = unwound = 0
    while slots<m+late:
        nxt = next_step(slots,CAP-fixed)
        price = staged_peak(slots,nxt)
        if price>CAP-fixed:
            status = "limit"
            refused = price-72*slots
            unwound = fixed+72*slots
            break
        admitted += price-72*slots
        high = max(high,fixed+price)
        slots = nxt
    stop = min(n,checkpoint(work,slots-m)[0]+1)
    if (status=="ok") != (m+late<=slots):
        raise ValueError("inconsistent final capacity")
    replay = read(work,build,first,stop,reserve-128)
    limited = int(status=="limit")
    return (status,0 if limited else m+late,high,spill,limited*spill,limited,refused,unwound,
            1+2*packed,2*(1-packed),narrow+2*packed*build,requested,committed,0,failed,admitted,
            path[0]*48,1,1,discarded,*trial,*replay,keep-m,first,skip,rank)


def forecast():
    for case in cases():
        for mode in arms(*case):
            yield *case,mode,*predict(*case,mode)


if __name__ == "__main__":
    print(*HEADER,sep="\t")
    for row in forecast():
        print(*row,sep="\t")
