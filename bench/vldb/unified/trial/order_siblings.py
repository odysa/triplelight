"""Validate one native source and its full output against the independent reader."""

import re

from flow_checks import integer, reader
from order_receipts import strict
from scale_policy import require

SIBLINGS = {"sop": "spo", "ops": "osp"}
GROUP_GRANT = 2 << 30
COLUMNS = {"schema", "order", "encoding", "rows", "sha256"}


def producer(feed, store, order):
    args = [feed, order, store]
    if order in SIBLINGS:
        args += ["--regroup", str(GROUP_GRANT)]
    return args


def regroup(bill, n):
    """One fixed vector of reversed tails. A sorted group contains at least two."""
    require(
        set(bill)
        == {
            "pair_bytes",
            "peak_pairs",
            "groups",
            "sorted_groups",
            "sorted_rows",
            "grant_bytes",
            "reserved_bytes",
            "scratch_file_bytes",
        }
        and all(integer(value) for value in bill.values()),
        "unexpected regroup counters",
    )
    groups, peak = bill["groups"], bill["peak_pairs"]
    sorts, moved = bill["sorted_groups"], bill["sorted_rows"]
    require(
        bill["pair_bytes"] == 16
        and bill["grant_bytes"] == GROUP_GRANT
        and bill["scratch_file_bytes"] == 0
        and min(n * 16, GROUP_GRANT) <= bill["reserved_bytes"] <= GROUP_GRANT
        and bill["reserved_bytes"] % 16 == 0
        and peak * 16 <= bill["reserved_bytes"],
        "pair reservation",
    )
    # With a fixed sum and a minimum group size, one group can
    # attain the maximum exactly when the remaining groups can take
    # the remaining rows. Sorted groups each need two, others one.
    require(
        0 < groups <= n
        and 0 < peak <= n
        and peak + groups - 1 <= n <= groups * peak
        and sorts <= groups
        and 2 * sorts <= moved <= peak * sorts
        and groups - sorts <= n - moved <= (groups - sorts) * peak
        and max(
            moved - 2 * sorts + 2 if sorts else 0,
            n - moved - (groups - sorts) + 1 if groups > sorts else 0,
        )
        >= peak,
        "inconsistent group counts",
    )


def feed_digest(data, order, rows, known):
    """Anchor a synthesized stream in the exact physical sibling read earlier."""
    if order not in SIBLINGS:
        require(set(data) == COLUMNS | {"sample", "sample_sha256"}, "feed keys")
        return reader(data, order, rows, known.get(order))
    source = SIBLINGS[order]
    require(
        set(data) == COLUMNS | {"source_order", "source_sha256", "regroup"}
        and data["schema"] == "native-regroup-v1"
        and data["encoding"] == "u64le[3]"
        and data["order"] == order
        and data["source_order"] == source
        and integer(data["rows"])
        and data["rows"] == rows
        and source in known
        and known[source] == data["source_sha256"]
        and re.fullmatch("[0-9a-f]{64}", data["sha256"])
        and known.get(order, data["sha256"]) == data["sha256"],
        "regroup provenance",
    )
    regroup(data["regroup"], rows)
    return data["sha256"]


def pipeline(folder, orders, n, known, rss_limit, reserve, seconds):
    """Accept only after the reader and all producers terminate successfully."""
    used = strict(folder / "resources.json")
    procs = used["processes"]
    require(
        used["status"] == "ok"
        and all(
            integer(used[k])
            for k in (
                "wall_ns",
                "samples",
                "rss_sampled_bytes",
                "free_low_bytes",
                "temporary_peak_sampled_bytes",
                "temporary_end_bytes",
                "rss_largest_process",
                "rss_sum_of_maxima",
            )
        )
        and 0 < used["wall_ns"] <= seconds * 10**9
        and used["samples"] > 0
        and used["sample_interval_s"] == 0.02
        and 0 <= used["rss_sampled_bytes"] <= rss_limit
        and used["free_low_bytes"] >= reserve
        and used["temporary_peak_sampled_bytes"] == used["temporary_end_bytes"] == 0
        and set(procs) == {*orders, "worker"},
        "incomplete or over-budget native pipeline",
    )
    peaks = []
    for process in procs.values():
        require(
            process["exit_code"] == 0
            and all(
                integer(process[k])
                for k in (
                    "max_rss_bytes",
                    "minor_faults",
                    "major_faults",
                    "in_blocks",
                    "out_blocks",
                )
            )
            and 0 < process["max_rss_bytes"] <= rss_limit
            and 0 <= process["user_s"] <= seconds
            and 0 <= process["system_s"] <= seconds,
            "incomplete process",
        )
        peaks.append(process["max_rss_bytes"])
    require(
        used["rss_largest_process"] == max(peaks)
        and used["rss_sum_of_maxima"] == sum(peaks),
        "inconsistent process maxima",
    )
    feeds = {}
    for order in orders:
        data = strict(folder / (order + ".log"))
        feed_digest(data, order, n, known)
        feeds[order] = data
    return dict(resources=used, feeds=feeds)
