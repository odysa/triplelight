"""Pre-register spill growth against current and unknown future output demand."""
from .staged import CAP, DEMANDS, HEADER as PRIOR, staged_peak

HEADER = ("profile", "second_build", *PRIOR)
BASE = "staged_packed"
MAIN = (BASE, "terminal", "certified")
MODES = (*MAIN, "eager", "fits", "covers", "ring", "strict")
# Fixed second-table size in the original 20 suffixes. Additional
# failures separate the two certificates and the ordinal lower bound.
BOUNDARIES = ((412, 257, 288), (412, 257, 289),
              (185, 513, 15), (185, 513, 16), (185, 513, 22), (185, 513, 23),
              (256, 513, 2), (256, 513, 16), (257, 513, 2),
              (269, 513, 2), (270, 513, 2), (354, 513, 2), (355, 513, 2),
              (445, 513, 13), (445, 513, 14),
              (468, 513, 1), (468, 513, 2), (469, 513, 1))


MATCHED = ((256, 513, 2), (256, 513, 16))


def ring(count):
    return 16*count + 8*(1 << (count-1).bit_length())


def lower(count):
    # Directly encode ordinal widths rather than count at each boundary.
    return 4*sum(max(1, ((i << 3).bit_length()+7)//8) for i in range(count))


def reader(free):
    return 128 + min(65536, max(4096, free//8))


def step(mode, count, last, n, space):
    end = n+max(n, 1)
    possible = [j for j in range(n+1, space//72+1) if staged_peak(n, j) <= space]
    if not possible:
        return n+1
    prior = [j for j in possible if not last and 72*j+48*n <= 30792]
    old = min(end, max(prior or possible))
    if mode == BASE or old == max(possible):
        return old
    if last:
        return max(possible) if staged_peak(old, max(possible)) > space else old
    if mode == "terminal" or old < end or staged_peak(old, max(possible)) <= space:
        return old
    if mode in ("certified", "fits", "ring", "strict"):
        def openable(j):
            free = CAP-40-ring(count)-24*count-72*j
            return free >= reader(free)
        possible = [j for j in possible if openable(j)]
    candidate = max([old, *possible])
    if mode in ("certified", "covers", "ring", "strict"):
        minimum = 0 if mode == "ring" else lower(count)
        ceiling = max(space, CAP-40-ring(count)-minimum-4224)
        required = staged_peak(old, old+1 if mode == "strict" else candidate+1)
        if required <= ceiling:
            return old
    return candidate


def predict(profile, count, early, late, mode):
    # The shifted profile moves exactly 4,576 bytes from build to probe.
    build = 3616 if profile == "shifted" else 32*count
    probe = 6624 if profile == "shifted" else 8*count
    spill = 3976*2+build+probe
    retained = 3976
    selected = 1
    fallback = 0
    peak = 40+2*(CAP//8+48)+32
    slots = 0

    def failure(denied, held):
        return ("limit", 0, peak, spill, spill, 1, denied, held, selected, fallback, retained)

    for i, target in enumerate((early, early+late)):
        live = 40+slots*72
        table = 20376 if not i else ring(count)+min(build, 24*count)
        if i:
            if build <= 24*count:
                selected += 1
                retained += build
            else:
                fallback += 1
        if live+table > CAP:
            return failure(table, live)
        peak = max(peak, live+table)
        read = reader(CAP-live-table)
        if live+table+read > CAP:
            return failure(read, live+table)
        fixed = 40+table+read
        peak = max(peak, fixed+slots*72)
        while slots < target:
            j = step(mode, count, bool(i), slots, CAP-fixed)
            required = staged_peak(slots, j)
            if required > CAP-fixed:
                return failure(required-slots*72, fixed+slots*72)
            peak = max(peak, fixed+required)
            slots = j
    return "ok", early+late, peak, spill, 0, 0, 0, 0, selected, fallback, retained


def forecast():
    for early, late in DEMANDS:
        for mode in MAIN:
            yield "wide", 412, early, late, mode, *predict("wide", 412, early, late, mode)
    for profile, cases in (("wide", BOUNDARIES), ("shifted", MATCHED)):
        for case in cases:
            for mode in MODES:
                yield profile, *case, mode, *predict(profile, *case, mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
