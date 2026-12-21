"""Registered output growth with one-word exact lengths and two matched suffixes."""
from .certified import BOUNDARIES, DEMANDS, HEADER, MATCHED, reader, ring
from .staged import CAP, staged_peak

MODES = ("bits", "dense")
EXACT = ((185, 514, 0), (185, 513, 23))


def files(profile, n):
    if profile == "shifted":
        return 3616, 6624
    return 32*n, 8*n


def capacity(slots, room, later, smaller):
    choices = [j for j in range(slots+1, room//72+1) if staged_peak(slots, j) <= room]
    if not choices:
        return slots+1
    end = slots+max(slots, 1)
    ordinary = min(end, max(choices))
    if later is not None:
        protected = [j for j in choices if 72*j+48*slots <= 30792]
        if protected and max(protected) < end:
            return max(protected)
    maximum = max(choices)
    if ordinary == maximum or staged_peak(ordinary, maximum) <= room:
        return ordinary
    if later is None:
        return maximum
    if smaller:
        return max(slots+1, ordinary-1)
    eligible = [j for j in choices if later-72*j >= reader(later-72*j)]
    target = max([ordinary, *eligible])
    if staged_peak(ordinary, target+1) > max(room, later-4224):
        return target
    return ordinary


def predict(profile, count, early, late, mode):
    build, probe = files(profile, count)
    table2 = ring(count)+min(build, count*24)
    spill = 7952+build+probe
    peak = 40+2*(CAP//8+48)+32
    slots = 0
    selected, fallback, retained = 1, 0, 3976

    def failure(denied, held):
        return ("limit", 0, peak, spill, spill, 1, denied, held,
                selected, fallback, retained)

    for i, target in enumerate((early, early+late)):
        live = 40+slots*72
        table = 20376 if i == 0 else table2
        if i == 1:
            if build <= count*24:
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
            j = capacity(slots, CAP-fixed, CAP-40-table2 if i == 0 else None, mode == "smaller")
            required = staged_peak(slots, j)
            if required > CAP-fixed:
                return failure(required-slots*72, fixed+slots*72)
            peak = max(peak, fixed+required)
            slots = j
    return "ok", early+late, peak, spill, 0, 0, 0, 0, selected, fallback, retained


def forecast():
    main = [(412, e, l) for e, l in DEMANDS]
    for profile, cases in (("wide", main), ("wide", BOUNDARIES), ("shifted", MATCHED), ("exact", EXACT)):
        for case in cases:
            for mode in (*MODES, "smaller") if profile == "exact" else MODES:
                yield profile, *case, mode, *predict(profile, *case, mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
