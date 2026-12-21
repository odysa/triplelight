"""Reconstruct direct frame counters from independently generated candidate IDs and ranks."""
from collections import Counter

from role_checks import one, require


def partitions(source, single):
    """The numbered stride realizes one occupied 64-ID word per source row."""
    values = source.values
    require(all(a + 64 == b for a, b in zip(values, values[1:])), "source stride")
    at = 0
    for i in range(1, len(values) + 1):
        if i == len(values) or not single and i - at > 768 and (source.start + i) % 256 == 0:
            yield values[at:i]
            at = i


def projections(prefixes, n, case, single):
    source = prefixes["source" + str(n)]
    targets = dict(first=["first"], all=["all"], three=["first", "all"], empty=["odd", "all"])
    yield source, source.frames()
    for group in partitions(source, single):
        live = set(group)
        for name in targets[case]:
            if not live:
                break
            side = prefixes[name]
            # One set bit per candidate word gives exactly one possible
            # fence owner, even at the end of a mixed frame.
            ranks = side.select(live)
            if ranks:
                yield side, ranks
            live.intersection_update(side.values)


def physical(side, ranks, sizes):
    payload = matched = rows = direct = 0
    for _, rank in ranks:
        start = rank * 256
        end = min(start + 256, side.rows)
        payload += sizes[rank]
        rows += end - start
        extent = min(end, side.end) - max(start, side.start)
        require(extent > 0, "out-of-prefix direct read")
        matched += extent
        direct += 256 if extent == 256 else 0
    return dict(frames=len(ranks), payload_bytes=payload, frame_rows=rows, matched_rows=matched,
                mask_rows=direct, decoded_rows=rows - direct, lane_rows=0, gap_frames=0,
                shared_frames=0, references=0, donor_retries=0, donor_bytes=0, donor_rows=0,
                donor_decoded_rows=0)


def check(events, expected):
    # The nested rolling callbacks can log target completion before their
    # driver closes. Compare the complete multiset, including duplicates.
    def bag(rows):
        return Counter(tuple(sorted(row.items())) for row in rows)
    require(not events["packed_boundary"] and bag(events["packed_access"]) == bag(expected),
            "direct read mismatch")
    kernel = one(events, "packed_filter") or one(events, "packed_multi")
    if expected:
        require(kernel and kernel["visits"] == sum(r["frames"] for r in expected[1:])
                and kernel["direct_frames"] == sum(r["mask_rows"] for r in expected) // 256,
                "wrong target visits or projected rows")
