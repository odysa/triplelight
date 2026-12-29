"""Exercise semantic rejection after bypassing the packet digests. Never edit the evidence."""

from collections import Counter
from fractions import Fraction
from itertools import pairwise
from xml.etree import ElementTree

import paired
import proof
import receipts as r
import summaries as s


def expect_rejection(why, *data):
    try:
        r.validate(*data)
    except ValueError as exc:
        r.require(why in str(exc), f"unexpected rejection {exc}")
    else:
        raise RuntimeError(f"accepted mutation for {why}")


def replace(data, index, column, replacement):
    lines = data.splitlines(keepends=True)
    i = lines[0][:-1].split(b"\t").index(column.encode("ascii"))
    cells = lines[index + 1][:-1].split(b"\t")
    updated = replacement.encode("ascii")
    r.require(cells[i] != updated, "mutation has no effect")
    cells[i] = updated
    lines[index + 1] = b"\t".join(cells) + b"\n"
    return b"".join(lines)


def corrupt(data):
    ref, worker, raw = data
    # Each corruption should fail even when the outer inventory is skipped.
    for i, key, value, reason in (
        (0, "sha256", "2" * 64, "ordered terms"),
        (0, "body_bytes", "90", "ordered terms"),
        (1, "action", "review-uv-01-drop", "action order"),
    ):
        expect_rejection(reason, replace(ref, i, key, value), worker, raw)

    for i, key, value, reason in (
        (3, "errors", "1", "worker settings"),
        (1, "child_exit", "0", "worker settings"),
        (6, "group", "1", "worker settings"),
        (16, "position", "2", "worker settings"),
        (143, "position", "2", "worker settings"),
        (21, "bridge_trace", "1", "worker settings"),
        (17, "launch_offset_ns", "0", "worker overlap"),
        (16, "peak_bytes", "0", "worker overlap"),
        (16, "query_ns", "1", "worker clock budget"),
    ):
        expect_rejection(reason, ref, replace(worker, i, key, value), raw)

    for i, key, value, reason in (
        (0, "status", "timeout", "response"),
        (0, "route", "pinned", "response"),
        (1, "key", "t-review-uv-01-drop", "response"),
        (2, "typed_id", "1", "response"),
        (3, "wire_id", "1", "response"),
        (4, "native_rows", "0", "response"),
        (320, "http_status", "500", "response"),
        (0, "bytes", "1", "response"),
        (0, "ns", "1", "diagnostic clock"),
        (0, "bridge_counts", "0 1 10335 53 121 6412 0 2767 5210 5099 0 1", "producer bounds"),
        (1, "bridge_counts", "1 1 10335 121 53 6413 1 2767 5210 5000 0 1", "different producer"),
        (0, "sort_counts", "10", "unexpected packed"),
        (640, "sort_counts", "5210 5210 4 329 3 4", "packed sort"),
        (1280, "group_counts", "packed 5210 1 247", "group geometry"),
        (1920, "group_counts", "mask 5210 2767 247 52 5400", "ordered mask"),
        (5120, "bridge_counts", "1", "trace in timed"),
        (5120, "ns", "0", "invalid call clock"),
        (5120, "ns", "150000000001", "invalid call clock"),
        (5121, "offset_ns", "0", "invalid call clock"),
        (6400, "drop_ns", "10", "invalid call clock"),
        (46079, "pass", "0", "response"),
        (46079, "ns", "0", "invalid call clock"),
    ):
        expect_rejection(reason, ref, worker, replace(raw, i, key, value))
    end = raw.rindex(b"\n", 0, -1) + 1
    expect_rejection("response", ref, worker, raw[:end])
    expect_rejection("assignment coverage", ref, worker, raw + raw[end:])


def boundaries():
    delta = Fraction(1, 10**30)
    target = Fraction(9, 10)
    ratios = {k: [s.THRESHOLD] * 16 for k in ("p99", "rss")}
    ratios.update({k: [s.THRESHOLD - delta] * 16 for k in r.PROJECTS})
    ratios["total"] = [target] * 16
    r.require(s.screen(ratios, r.BLOCKS) == "total", "strict time test")
    ratios["total"][0] -= delta
    r.require(s.screen(ratios, r.BLOCKS) == "-", "inclusive p99 and RSS")
    ratios["rg"] = [s.THRESHOLD] * 16
    ratios["p99"][7] += delta
    ratios["rss"][1] += delta
    r.require(s.screen(ratios, r.BLOCKS) == "rg+p99+rss", "strict project and inclusive bounds")
    r.require(
        s.nearest(range(1, 161), 99) == 159 and s.median(range(16)) == Fraction(15, 2), "rank ties"
    )
    graph = {1: [2], 2: [1], 3: [4]}
    masks = proof.propagate(graph, [1, 3])
    r.require(masks == {1: 1, 2: 1, 4: 2}, "positive path cycle and absent zero-hop")


def balance():
    orders = [r.request_order("timed", b) for b in r.BLOCKS]
    r.require(orders == [line[::-1] for line in reversed(orders)], "mirrored order")
    for j in r.ROSTERS:
        r.require(orders[2 * j] == orders[2 * j + 1], "unmatched rosters")
    for key in r.KEYS:
        indexes = [line.index(key) for line in orders]
        r.require(
            sorted(i // 40 for i in indexes)
            == sorted(i % 4 for i in indexes)
            == [j for j in range(4) for _ in range(4)],
            "quarter and spelling balance",
        )
    for api in r.APIS:
        lines = [
            [
                arm
                for stage, kind, arm, block, _ in r.schedule()
                if stage == "timed" and kind == api and block == b
            ]
            for b in r.BLOCKS
        ]
        r.require(
            all(sorted(col) == sorted(r.ARMS * 4) for col in zip(*lines, strict=True)),
            "arm position balance",
        )
        r.require(
            all(lines[2 * j] == lines[2 * j + 1][::-1] for j in r.ROSTERS),
            "unmatched arm order",
        )
        counts = Counter(edge for line in lines for edge in pairwise(line))
        r.require(
            counts == {(a, b): 4 for a in r.ARMS for b in r.ARMS if a != b},
            "arm predecessor balance",
        )


def paired_controls():
    delta = Fraction(1, 10**30)
    key = r.KEYS[0]
    for api in r.APIS:
        for pair in s.PAIRS:
            earlier = [
                paired.SLOTS[api, pair[0], b] < paired.SLOTS[api, pair[1], b] for b in r.BLOCKS
            ]
            # A fixed multiplicative penalty for each slot cancels within each reversal.
            ratios = [
                Fraction(2 ** paired.SLOTS[api, pair[0], b], 2 ** paired.SLOTS[api, pair[1], b])
                for b in r.BLOCKS
            ]
            row = paired.profile(api, pair, key, ratios)
            r.require(
                row["earlier"] < 1 < row["later"]
                and row["paired_ratio"] == 1
                and row["adverse_pairs"] == 0
                and not row["paired_loss"],
                "synthetic order penalty",
            )
            for shifted in (s.THRESHOLD, s.THRESHOLD + delta):
                for uplift in (shifted, 1 / shifted):
                    values = [uplift if first else 1 / uplift for first in earlier]
                    p = paired.profile(api, pair, key, values)
                    mid = paired.centers(values, p)
                    r.require(
                        (mid["arithmetic_loss"], mid["pooled_log_loss"], mid["matched_log_loss"])
                        == (1, 0, 0),
                        "arithmetic and log tie",
                    )
                    r.require(
                        p["order_above_band"] == (uplift > s.THRESHOLD)
                        and p["order_below_band"] == (uplift < 1 / s.THRESHOLD)
                        and not p["paired_loss"]
                        and p["median_ratio"] > 1,
                        "exact order boundary",
                    )
            for change in (0, delta):
                p = paired.profile(api, pair, key, [Fraction(3, 2) + change] * 16)
                r.require(
                    p["paired_severe"] == bool(change)
                    and p["paired_loss"]
                    and p["both_orders_loss"]
                    and p["adverse_pairs"] == 8,
                    "exact severe boundary",
                )
    ratios = {k: [Fraction(1)] * 16 for k in (*r.PROJECTS, "p99", "rss")}
    ratios["total"] = [Fraction(9, 10)] * 16
    ratios["total"][0] -= delta
    rosters, mirrors = s.removals({}, ratios)
    for rows in (rosters, mirrors):
        r.require(
            [x["without_failed"] for x in rows] == ["total"] + ["-"] * (len(rows) - 1),
            "matched deletion retains strict threshold",
        )


def self_test(data, report, svg):
    balance()
    boundaries()
    paired_controls()
    corrupt(data)
    primary = [x for x in report.screens if x["primary"]]
    r.require(
        (len(report.screens), len(primary), sum(x["passed"] for x in primary)) == (24, 8, 8),
        "primary denominator",
    )
    failed = [
        (x["api"], x["phase"], x["pair"], x["failed"]) for x in report.screens if not x["passed"]
    ]
    r.require(failed == [("http", p, "MF", "total") for p in s.PASSES], "negative controls")
    metrics = (
        "losses",
        "negative_actions",
        "slower_observations",
        "observations_over_1_5",
        "loo_failed",
        "paired_losses",
        "both_orders",
        "roster_failed",
        "mirror_failed",
    )
    r.require(
        tuple(sum(x[k] for x in primary) for k in metrics) == (66, 24, 3177, 257, 0, 78, 29, 0, 0),
        "lost regressions",
    )
    r.require(
        tuple(sum(x[k] for x in report.screens) for k in metrics)
        == (151, 45, 6576, 516, 32, 168, 73, 16, 8),
        "full-panel loss denominator",
    )
    r.require(
        (len(report.blocks), len(report.rosters), len(report.mirrors)) == (384, 192, 96),
        "deletion coverage",
    )
    primary_changes = [x for x in report.changes if x["pair"] in s.PRIMARY]
    fields = (
        "arithmetic",
        "pooled_log",
        "matched_log",
        "arithmetic_to_pooled_removed",
        "pooled_to_matched_removed",
        "pooled_to_matched_added",
        "all_three",
    )
    r.require(
        tuple(sum(x[k] for x in primary_changes) for k in fields) == (66, 64, 78, 2, 15, 29, 49),
        "change of center accounting",
    )
    xml = ElementTree.fromstring(svg)
    circles = xml.findall("{http://www.w3.org/2000/svg}circle")
    r.require(
        len(circles) == 64 and all(260 <= int(x.get("cx")) <= 680 for x in circles),
        "chart coverage",
    )
