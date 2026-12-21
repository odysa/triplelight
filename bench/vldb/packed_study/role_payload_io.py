"""Decompose requested SPO/POS bytes into ordinary misses and explicit rank windows."""
from collections import Counter
from itertools import combinations

from role_checks import records, require
from role_cost import first, runs


def projections(events, sides, route):
    driver, others = first(sides)
    if route == "scalar":
        return
    if route in ("postings", "target"):
        materialized = sides if route == "postings" else others
        for side, receipt in zip(materialized, events["packed_tail"], strict=True):
            if receipt["action"] == "build":
                yield side, side.frames()
        if route == "target":
            yield driver, driver.frames()
        return
    # Regenerate rank choices one ID at a time. Here a source fits
    # in one batch and no short terminal exception is possible.
    yield driver, driver.frames()
    live = set(driver.values)
    for side in sorted(others, key=lambda part: len(part.values)):
        if not live:
            break
        ranks = side.select(live)
        if ranks:
            yield side, ranks
        live.intersection_update(side.values)


def blocks(graph, side, ranks):
    matched = rows = 0
    for _, rank in ranks:
        end = min(side.rows, 256 * (rank + 1))
        rows += end - 256 * rank
        matched += min(end, side.end) - max(256 * rank, side.start)
    return dict(frames=len(ranks), payload_bytes=graph.bytes(ranks), matched_rows=matched,
                frame_rows=rows, references=0)


def verify_bytes(graph, side, ranks, mode, boundary, access):
    edges = side.edges() if mode == "edges" else side.partial() if mode == "partial" else set()
    number = 0 if boundary is None else boundary["frames"]
    require((boundary is None or 0 < number <= 2) and ranks <= side.frames(), "unexpected reuse")
    # The anonymous record can be ambiguous when two equal-size edges
    # have equal match counts. All compatible assignments must cost alike.
    possibilities = set()
    for cached in combinations(edges & ranks, number):
        if cached and blocks(graph, side, cached) != boundary:
            continue
        remaining = ranks.difference(cached)
        physical = blocks(graph, side, remaining)
        masks = sum(256 for _, i in remaining if side.start <= i * 256 and (i + 1) * 256 <= side.end)
        physical.update(mask_rows=masks, decoded_rows=physical["frame_rows"] - masks,
                        lane_rows=0, gap_frames=0, shared_frames=0, donor_retries=0,
                        donor_bytes=0, donor_rows=0, donor_decoded_rows=0)
        if physical == access:
            possibilities.add(runs(remaining))
    require(len(possibilities) == 1, "unaccounted compressed frames")
    return possibilities.pop()


def accesses(lines):
    boundary = None
    for line in lines:
        if line.startswith("packed_boundary "):
            require(boundary is None, "unpaired boundary")
            boundary, = records([line])["packed_boundary"]
        elif line.startswith("packed_access "):
            access, = records([line])["packed_access"]
            yield boundary, access
            boundary = None
    require(boundary is None, "missing access")


def read_work(graph, sides, mode, route, lines, events):
    slots = events["role_io"]
    require([row["slot"] for row in slots] == list(range(9)), "missing physical slot")
    for item in slots:
        require(set(item) == {"slot", "reads", "bytes", "hits", "misses", "evictions"}
                and all(type(n) is int and n >= 0 for n in item.values()), "malformed physical work")
    direct = {"spo": Counter(), "pos": Counter()}
    totals = Counter()
    for (side, ranks), (boundary, access) in zip(projections(events, sides, route), accesses(lines), strict=True):
        calls = verify_bytes(graph, side, ranks, mode, boundary, access)
        amount = access["payload_bytes"]
        direct[side.order].update(packed=amount, frames=access["frames"], calls=calls)
        totals.update(direct=amount, direct_calls=calls, frames=access["frames"],
                      decoded=access["decoded_rows"], masks=access["mask_rows"])
        if boundary:
            totals.update(reused=boundary["payload_bytes"], reused_frames=boundary["frames"],
                          reused_rows=boundary["matched_rows"])
    prices = {}
    for order, slot in (("spo", 0), ("pos", 3)):
        actual, projected = slots[slot], direct[order]
        require(actual["reads"] >= actual["misses"] + projected["calls"]
                and actual["bytes"] >= projected["packed"], "direct work exceeds total")
        prices[order] = dict(bytes=actual["bytes"], reads=actual["reads"], misses=actual["misses"],
                             packed=projected["packed"], frames=projected["frames"])
        totals.update(bytes=actual["bytes"], reads=actual["reads"], misses=actual["misses"],
                      ordinary=actual["bytes"] - projected["packed"], hits=actual["hits"],
                      evictions=actual["evictions"])
    for group, indices in (("optional", (2,)), ("dictionary", (6, 7)), ("other", (1, 4, 5, 8))):
        for field in ("reads", "bytes", "misses", "evictions"):
            totals[f"{group}_{field}"] = sum(slots[i][field] for i in indices)
    totals.update(all_bytes=sum(row["bytes"] for row in slots), all_reads=sum(row["reads"] for row in slots))
    return prices, totals
