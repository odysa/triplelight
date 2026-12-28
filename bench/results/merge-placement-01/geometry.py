"""Predict logical 256-row PSO block selection on the six synthetic layouts."""
from bisect import bisect_left, bisect_right
from itertools import accumulate
from math import ceil


def fixture(degree, placement, phase):
    """Reconstruct subject multiplicities from anchor ranks and filler groups."""
    weights = [0] * 51_200
    wanted = []
    for i in range(10_240):
        subgroup, role = divmod(i, 5)
        quarter = i // 2_560
        x = i + 40 * ((i + 10) // 20) + 10_240 * ((quarter + 1) // 2)
        weights[x] = 5
        chosen = 2 if (subgroup + quarter) % 4 == phase else 1
        if role not in (1, 2) or role == chosen:
            wanted.append(x)
    for g in range(512):
        stripe, j = divmod(g, 256)
        local = placement == "alternate" or (placement == "partial" and g % 8 == 0)
        slot = j * 60 + 10 + 10_240 * (j >= 128) if local else 7_680 + j * 40
        start = stripe * 25_600 + slot
        weights[start:start + 40] = [5] * 40 if degree == "uniform" else [161] + [1] * 39
    # The next predicate contributes the first greater fence after the last equality.
    counts = list(accumulate(weights))
    if counts[-1] != 153_600 or len(wanted) != 8_192:
        raise ValueError("fixture mismatch")
    upper = [bisect_left(counts, row) for row in range(256, counts[-1] + 1, 256)]
    return upper + [51_200], wanted


def forecast(upper, wanted):
    """Count inclusive interval hits for nonempty sorted requests and sorted fences."""
    lo = bisect_left(upper, wanted[0])
    hi = min(bisect_right(upper, wanted[-1]) + 1, len(upper))
    selected = hits = 0
    for j in range(lo, hi):
        k = bisect_left(wanted, upper[j - 1]) if j else 0
        selected += k < len(wanted) and wanted[k] <= upper[j]
        v = bisect_left(wanted, upper[j])
        hits += v < len(wanted) and wanted[v] == upper[j]
    n = hi - lo
    return dict(considered=n, selected=selected, skipped=n - selected, fence_hits=hits,
                accepted=4 <= n <= 4096 and 2 * selected <= n, batches=ceil(selected / 16))


def early(upper, wanted):
    """Prospective short circuit with an already known sorted last key."""
    start = bisect_left(upper, wanted[0])
    end = min(len(upper), bisect_right(upper, wanted[-1]) + 1)
    n = end - start
    if not 4 <= n <= 4096:
        return False, 0, 0
    last, touched, j = -1, 0, start
    for count, key in enumerate(wanted, 1):
        while j < end:
            if upper[j] >= key:
                if last != j:
                    touched += 1
                    last = j
                    if 2 * touched > n:
                        return False, count, touched
                if upper[j] > key:
                    break
            j += 1
    return True, len(wanted), touched


def marker(layout, phase):
    bounds, keys = fixture(*layout.split("_"), phase)
    m = forecast(bounds, keys)
    if not m["accepted"]:
        return "declined accepted=0 declined=1 considered=0 skipped=0 loaded=0 fence_hits=0"
    return ("accepted accepted=1 declined=0 considered={considered} skipped={skipped}"
            " loaded={selected} fence_hits={fence_hits}").format(**m)
