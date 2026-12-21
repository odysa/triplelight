"""Register two hidden probe suffixes and staged output-growth boundaries."""
from itertools import product

CAP = 64_089
MODES = ("flat", "packed", "guarded", "staged_flat", "staged_flat_open",
         "staged_packed", "staged_packed_open")
DEMANDS = ((257, 102), (358, 0), (420, 0), (256, 103), (357, 0), (359, 0),
           (384, 0), (385, 0), (513, 0), (513, 1), (513, 2), (257, 116),
           (257, 117), (257, 101), (258, 102), (257, 257), (257, 258),
           (257, 0), (257, 290), (258, 0))
HEADER = ("early", "late", "mode", "status", "rows", "peak", "spill", "aborted",
          "refusals", "refused", "unwound", "selected", "fallback", "retained")


def staged_peak(n, j):
    # Simultaneous requests when moving each vector separately, then
    # accounting for all eventual ID arrays, one 24-byte array per slot.
    return max(72*n+24*j, 48*n+48*j, 72*j)


def limits(mode):
    packed = mode in ("packed", "guarded", "staged_packed", "staged_packed_open")
    staged = mode.startswith("staged")
    guard = mode in ("guarded", "staged_flat", "staged_packed")
    return packed, staged, guard


def predict(early, late, mode):
    packed, staged, guard = limits(mode)
    spill = 3976*2+412*(8+32)
    peak = 40+2*(CAP//8+48)+32
    slots = 0
    selected = int(packed)
    retained = 3976*selected
    fallback = 0

    def failure(denied, held):
        return ("limit", 0, peak, spill, spill, 1, denied, held,
                selected, fallback, retained)

    for i, target in enumerate((early, early+late)):
        if i == 1:
            fallback = int(packed)
        table = (20376 if packed else 28712) if i == 0 else 20576
        live = 40+slots*72
        if live+table > CAP:
            return failure(table, live)
        peak = max(peak, live+table)
        reader = 128+max(4096, (CAP-live-table)//8)
        if live+table+reader > CAP:
            return failure(reader, live+table)
        fixed = 40+table+reader
        space = CAP-fixed
        peak = max(peak, fixed+slots*72)
        while slots < target:
            end = slots+max(slots, 1)
            # Search the entire discrete step. The Rust implementation
            # instead inverts its three analytic inequalities directly.
            possible = range(slots+1, end+1)
            protected = [j for j in possible if guard and i == 0 and 72*j+48*slots <= 30792]
            if staged:
                choices = [j for j in possible if staged_peak(slots, j) <= space]
                j = max(protected or choices or [slots+1])
                required = staged_peak(slots, j)
                if required > space:
                    return failure(required-slots*72, fixed+slots*72)
            else:
                if 120*slots > space:
                    return failure(48*slots, fixed+slots*72)
                peak = max(peak, fixed+120*slots)
                choices = [j for j in possible if 72*j+48*slots <= space]
                if not choices:
                    return failure(72, fixed+120*slots)
                j = max(protected or choices)
                required = 72*j+48*slots
            peak = max(peak, fixed+required)
            slots = j
    return "ok", early+late, peak, spill, 0, 0, 0, 0, selected, fallback, retained


def forecast():
    for (early, late), mode in product(DEMANDS, MODES):
        yield early, late, mode, *predict(early, late, mode)


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
