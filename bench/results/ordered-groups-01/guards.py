"""Exercise semantic rejection after bypassing the packet digests. Never edit the evidence."""

from collections import Counter
from fractions import Fraction
from itertools import pairwise
from xml.etree import ElementTree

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
    ):
        expect_rejection(reason, ref, worker, replace(raw, i, key, value))
    end = raw.rindex(b"\n", 0, -1) + 1
    expect_rejection("response", ref, worker, raw[:end])
    expect_rejection("assignment coverage", ref, worker, raw + raw[end:])


def boundaries():
    delta = Fraction(1, 10**30)
    target = Fraction(9, 10)
    ratios = {k: [s.THRESHOLD] * 8 for k in ("p99", "rss")}
    ratios.update({k: [s.THRESHOLD - delta] * 8 for k in r.PROJECTS})
    ratios["total"] = [target] * 8
    r.require(s.screen(ratios, r.BLOCKS) == "total", "strict time test")
    ratios["total"][0] -= delta
    r.require(s.screen(ratios, r.BLOCKS) == "-", "inclusive p99 and RSS")
    ratios["rg"] = [s.THRESHOLD] * 8
    ratios["p99"][7] += delta
    ratios["rss"][1] += delta
    r.require(s.screen(ratios, r.BLOCKS) == "rg+p99+rss", "strict project and inclusive bounds")
    r.require(
        s.nearest(range(1, 161), 99) == 159 and s.median(range(8)) == Fraction(7, 2), "rank ties"
    )
    graph = {1: [2], 2: [1], 3: [4]}
    masks = proof.propagate(graph, [1, 3])
    r.require(masks == {1: 1, 2: 1, 4: 2}, "positive path cycle and absent zero-hop")


def balance():
    orders = [r.request_order("timed", b) for b in r.BLOCKS]
    r.require(orders == [line[::-1] for line in reversed(orders)], "mirrored order")
    for key in r.KEYS:
        indexes = [line.index(key) for line in orders]
        r.require(
            sorted(i // 40 for i in indexes)
            == sorted(i % 4 for i in indexes)
            == [0, 0, 1, 1, 2, 2, 3, 3],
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
            all(sorted(col) == sorted(r.ARMS * 2) for col in zip(*lines, strict=True)),
            "arm position balance",
        )
        counts = Counter(edge for line in lines for edge in pairwise(line))
        r.require(
            counts == {(a, b): 2 for a in r.ARMS for b in r.ARMS if a != b},
            "arm predecessor balance",
        )


def self_test(data, report, svg):
    balance()
    boundaries()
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
    )
    r.require(
        tuple(sum(x[k] for x in primary) for k in metrics) == (93, 24, 1606, 133, 14),
        "lost regressions",
    )
    xml = ElementTree.fromstring(svg)
    circles = xml.findall("{http://www.w3.org/2000/svg}circle")
    r.require(
        len(circles) == 64 and all(260 <= int(x.get("cx")) <= 680 for x in circles),
        "chart coverage",
    )
