"""Direct tiny checks of packed bit positions, disjoint segments and aggregate admission."""

from copy import deepcopy
from random import Random

from audit import check_arm
from model import (
    Lane,
    guarantee,
    histogram_policy,
    lane_bytes,
    prefix,
    require,
    selector,
    separate_marks,
    up,
)


def intervals():
    # Dynamic program over cycle lengths, independent of the closed form.
    for step in (1, 2, 5, 14, 23):
        best = [0]
        for u in range(1, 121):
            best.append(
                max(
                    best[u - cycle] + (up(cycle, step) if cycle > step else 0)
                    for cycle in range(1, u + 1)
                )
            )
            require(best[-1] == separate_marks(u, step), "cycle bound")
    require(not lane_bytes(14, 1, True), "small lane has no index")
    require(lane_bytes(15, 0, False) == {"headers": 16}, "header without marks")


def literal(lane, page, step, rng):
    """A disjoint partition need not be an actual cycle decomposition for these bounds."""
    sets = []
    scan = []
    covered = set()
    for index in range(lane.length):
        first = 8 * lane.offset + index * lane.width
        pages = set(range(first // (8 * page), (first + lane.width - 1) // (8 * page) + 1))
        sets.append(pages)
        covered.update(pages)
        scan.append(len(covered))
    footprint = prefix(lane, page)
    require(footprint.scan == sum(scan), "literal first-hit comparison")
    require(footprint.straddles == sum(len(v) > 1 for v in sets), "page crossing")
    require(footprint.lane_pages == len(covered), "complete lane")
    order = list(range(lane.length))
    rng.shuffle(order)
    hits = [0] * lane.length
    i = 0
    while i < lane.length:
        chunk = order[i : i + rng.randint(1, step)]
        pages = set().union(*(sets[j] for j in chunk))
        for j in chunk:
            hits[j] = len(pages)
        i += len(chunk)
    for h in (0, 1, 3, 9):
        lower, upper = guarantee(lane, page, footprint, h)
        require(sum(a > b + h for a, b in zip(scan, hits, strict=True)) >= lower, "strict targets")
        require(sum(hits) + h * lane.length <= upper, "page upper")
    return sum(scan), sum(hits), footprint.straddles


def test_pages():
    rng = Random(455)
    for page in (32, 64, 4096, 16384):
        for n, width in ((1, 9), (14, 10), (15, 10), (101, 9), (511, 16), (1027, 18)):
            for off in (0, 8, page - 8):
                literal(Lane(n, width, off), page, 14, rng)

    # The nominal threshold need not be the actual step and cannot simply replace it.
    strides = (12, 12, 12, 12, 13, 14, 5, 4)
    lanes = [
        Lane(n, 17, 8 * (1 + i))
        for i, n in enumerate((8192, 16384, 4096, 8192, 8192, 150, 128, 32))
    ]
    bins = {}
    for lane, k in zip(lanes, strides, strict=True):
        bins[str(k)] = bins.get(str(k), 0) + lane.length
    for page in (128, 512):
        actions = []
        gain = 0
        for lane, k in zip(lanes, strides, strict=True):
            original, cost, split = literal(lane, page, k, rng)
            charge = 2 + up(lane.max_side() + page - 8, page)
            cap = min(lane.length * prefix(lane, page).lane_pages, 12 * lane.length + 14 * split)
            if cap + lane.length * charge < original:
                actions.append(lane.length)
                gain += original - cost - lane.length * charge
        decision = selector(lanes, page, bins, 12)
        require(0 < len(actions) < len(lanes), "both decisions")
        require(decision["chosen_slots"] == sum(actions), "selected targets")
        require(gain >= decision["saved_floor"], "histogram guarantee")
    require(
        histogram_policy([100, 100], 12, {"12": 100, "13": 180, "14": 20}) == (220, 100), "lane cap"
    )


def exercise(inp, records):
    intervals()
    test_pages()
    faults = (
        ("base", "numeric", 0, "size fields"),
        ("base", "sidecar_bytes", 1, "sidecar"),
        ("base", "numeric_cap", 1, "numeric cap"),
        ("base", "image_sha256", "0" * 64, "coarse identity"),
        ("slots_by_stride", "14", 1, "slot coverage"),
        ("totals", "landmarks", 1 << 30, "segments"),
        ("totals", "scan_fields", 1, "prefix fields"),
        ("totals", "segments", 30000, "segments"),
        ("totals", "checked", 1, "field bounds"),
        ("totals", "trusted", 1, "field bounds"),
        ("totals", "worst", 15, "worst segment"),
        ("totals", "checks", 1, "point sample"),
        ("totals", "scan_pages_4096", 1, "prefix pages"),
        ("totals", "residual_pages_4096", 1, "residual pages"),
        ("totals", "all_lane_pages_16384", 1, "index pages"),
        ("totals", "slots_in_residual_page_losing_lanes_16384", 1 << 30, "losing slots"),
        ("totals", "pivots", 0, "pivot count"),
    )
    for mode, r in records.items():
        for section, k, value, expected in faults:
            altered = deepcopy(r)
            target = altered if section == "base" else altered[section]
            target[k] = value
            try:
                check_arm(mode, altered, inp)
            except ValueError as error:
                require(expected in str(error), f"wrong rejection {error!s}")
            else:
                raise ValueError("accepted fault " + k)
