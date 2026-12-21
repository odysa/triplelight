"""A deterministic two-file growth witness and a reserved-credit repair."""
from itertools import product

ORDERS = ("narrow", "wide", "together")
HITS = (255, 256, 257, 258, 357, 358, 359)
MODES = ("flat", "packed", "guarded")
HEADER = ("first", "hits", "mode", "status", "rows", "peak", "spill", "aborted",
          "refusals", "refused", "unwound", "selected", "fallback", "retained")
CAP = 64089


def partition_jobs(order, hits):
    # Input ordinals 0..512, then 513..1178. All 666 rows in the
    # second build file use a full-width inline literal.
    narrow = 513, 3976, hits
    wide = 666, 666*32, 0
    if order == "together":
        return ((513+666, 3976+666*32, hits),)
    return (narrow, wide) if order == "narrow" else (wide, narrow)


def read(free):
    return max(4096, min(65536, free//8)) + 32 + 2*48


def predict(order, hits, mode):
    # The merged file fails its reader charge before any output.
    spill = 3976*2+666*(8+32)
    peak = 40+2*(CAP//8+48)+32
    held = 40
    selected = fallback = retained = 0
    capacity = 0
    jobs = partition_jobs(order, hits)

    def failure(request, live):
        return "limit", 0, peak, spill, spill, 1, request, live, selected, fallback, retained

    for j, (n, size, answers) in enumerate(jobs):
        eligible = mode != "flat" and size <= 24*n
        selected += int(eligible)
        fallback += int(mode != "flat" and not eligible)
        base = 8*(1 << (n-1).bit_length()) + 16*n
        index = base + (size if eligible else 24*n)
        raw = CAP-held-base-24*n
        available = CAP-held-index
        if available < 0:
            return failure(index, held)
        peak = max(peak, held+index)
        reader = read(available)
        if reader > available:
            return failure(reader, held+index)
        peak = max(peak, held+index+reader)
        retained += size*int(eligible)
        credit = 0
        if mode == "guarded" and j+1 < len(jobs) and raw >= read(raw):
            credit = available-reader-(raw-read(raw))
        while capacity < answers:
            live = held+index+reader
            overlap = 48*capacity
            if live+overlap > CAP:
                return failure(overlap, live)
            live += overlap
            peak = max(peak, live)
            actual = (CAP-live)//72
            shadow = max(0, CAP-live-credit)//72
            if actual == 0:
                return failure(72, live)
            add = min(max(1,capacity), shadow or actual)
            capacity += add
            held += 72*add
            peak = max(peak, live+72*add)
    return "ok", hits, peak, spill, 0, 0, 0, selected, fallback, retained


def forecast():
    for first, hits, mode in product(ORDERS, HITS, MODES):
        yield first, hits, mode, *predict(first,hits,mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
