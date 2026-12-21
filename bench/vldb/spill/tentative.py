"""Register repeatable final-run trials against the two-move policy.

An overflow discards the private suffix, releases the whole reader and
table, then reevaluates the existing plan and reads from record zero.
The ordinary schedule is an unrestricted capacity-graph search.
"""
from . import repacking as base
from .contraction import CAP, TOTAL, files, next_step, reach, reader, ring, staged_peak

MODES = ("dispatch", "tentative", "price1", "price4")
FAULTS = tuple("trial_" + mode for mode in base.FAULTS)
COUNTERS = ("trials", "rewinds", "discarded", "trial_records", "trial_consumed",
            "trial_fetched", "replay_records", "replay_consumed", "replay_fetched")
HEADER = (*base.HEADER[:4], "order", *base.HEADER[4:], *COUNTERS)


def cases():
    for profile, n, early, late, _ in base.scenarios():
        yield profile, n, early, late, "front"
    for profile, n, early, tails in (
        ("via",185,399,(114,117,300,303)),
        ("risk",256,513,(15,16,36,37)),
        ("shifted",256,513,(0,1,2,16)),
    ):
        for late in tails:
            for order in ("front", "back"):
                if not late and order == "back":
                    continue
                if order == "front" and late in {
                    "via": (300,303), "risk": (15,16,36,37), "shifted": (2,16),
                }[profile]:
                    continue
                yield profile, n, early, late, order


def prefix(profile, n, m):
    count = 300 if profile == "price" else 513
    narrow = 4*sum(max(1, ((i << 3).bit_length()+7)//8) for i in range(count))
    table = ring(count) + narrow
    reserve = table + reader(TOTAL-table)
    shadow = TOTAL - ring(count) - 24*count
    wide, _ = files(profile, n)
    net = TOTAL - ring(n) - min(wide, n*24)
    start = 40+2*(CAP//8+48)+32
    high, admitted, slots = max(start,40+reserve), start+reserve, 0
    while slots < m:
        nxt = next_step(slots, TOTAL-reserve, shadow-reader(shadow), net)
        price = staged_peak(slots,nxt)
        if price > TOTAL-reserve:
            raise ValueError("first file failed")
        high = max(high, 40+reserve+price)
        admitted += price-72*slots
        slots = nxt
    return slots, net, high, admitted, narrow


def arms(profile, n, early, late, order):
    faults = profile == "via" and ((order == "front" and late != 114)
                                    or (order == "back" and late == 117))
    return MODES + FAULTS if faults else MODES


def reads(profile, n, late, order, spare, window):
    # Charge the whole build. A hit may overflow partway through a
    # chain. The probe containing that hit has already been decoded.
    fan = {"via":3, "fan":3, "price":3, "small":4}.get(profile,1)
    hits = [True]*(late//fan)
    work = [(True,8) for _ in hits]
    for i in range(n-len(hits)):
        lane = 8
        if profile == "shifted":
            lane = 28 if i < 120+4*late else 24
        work.append((False,lane))
    if order == "back":
        work.reverse()
    build, length = files(profile,n)
    if sum(size for _,size in work) != length:
        raise ValueError("probe length")
    used = records = 0
    for hit,size in work:
        used += size
        records += 1
        if hit:
            spare -= fan
        if spare < 0:
            break
    # Expected aligned fills on a regular local file. Retain any
    # short-read observation separately if the platform differs.
    fetched = min(length, ((used+window-1)//window)*window)
    return n+records, build+used, build+fetched


def predict(profile, n, early, late, order, mode):
    original = mode.removeprefix("trial_") if mode in FAULTS else "double_credit"
    result = dict(zip(base.HEADER[5:],base.forecast_one(profile,n,early,late,original), strict=True))
    slots, net, high, admitted, narrow = prefix(profile,n,early)
    path = base.schedule("double_credit", early, slots, n, net)
    price = sum(path)*48
    weight = {"price1": 1,"price4":4}.get(mode,0)
    build, file = files(profile,n)
    if (mode == "dispatch" or not path or weight*(build+file) > price or not reach(net,slots)
            or base.peak(early,slots,path[0],True) > TOTAL):
        return (*result.values(), *(0,)*len(COUNTERS))
    table = TOTAL-net
    scan = reader(net-72*slots)
    trial = reads(profile,n,late,order,slots-early,scan-128)
    packed = int(build <= n*24)
    peak = max(high,40+slots*72+table+scan)
    if early+late <= slots:
        # Keep the completed trial. There is no header installation,
        # no additional growth and only the original two index builds.
        return ("ok",early+late,peak,2*narrow+build+file,0,0,0,0,1+packed,
                1-packed,narrow+packed*build,0,0,0,0,admitted+table+scan,0,
                1,0,0,*trial,0,0,0)
    result["peak"] = max(peak,result["peak"])
    result["admitted"] += table+scan
    result["selected"] += packed
    result["fallback"] += 1-packed
    result["retained"] += packed*build
    destination = slots
    for i,cap in enumerate(path,1):
        if base.fail(original,i):
            break
        destination = cap
    reserve = reader(net-72*destination)
    maximum = reach(net,destination)
    if (result["status"] == "ok") != (early+late <= maximum):
        raise ValueError("registered reach differs from terminal append")
    replay = reads(profile,n,late,order,maximum-early,reserve-128)
    return (*result.values(), 1,1,slots-early,*trial,*replay)


def forecast():
    for case in cases():
        for mode in arms(*case):
            yield *case, mode, *predict(*case,mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
