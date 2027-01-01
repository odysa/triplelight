"""Check measured streams, including unsuccessful requests, against both audits."""

import importlib.util
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "layout_audit", ROOT.parent / "embedded-bridge-layout-01" / "verify.py"
)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

require = audit.require
FACTORS = ["one-4096", "split-4096", "point-4096", "both-4096"]


def measure(log, empty):
    builds = re.findall(
        r"^measure \S+/P(\d+) \S+/P(\d+) rows=(\d+) edges=(\d+) entries=(\d+) bytes=(\d+) ns=(\d+)$",
        log,
        re.M,
    )
    expected = [
        (106, 31, 6468378, 8531447, 3196 if empty else 4460243),
        (19, 625, 2794107, 2807145, 33258 if empty else 92420),
    ]
    require(len(builds) == 2, builds)
    skips = re.findall(r"^absence probes=(\d+) skipped=(\d+)$", log, re.M)
    require(len(skips) == (2 if empty else 0), skips)
    for i, raw in enumerate(builds):
        *spec, size, ns = map(int, raw)
        require(tuple(spec) == expected[i] and size > 0 and ns > 0, raw)
        if empty:
            probes, skipped = map(int, skips[i])
            require(spec[2] <= probes <= spec[3] and probes + skipped == spec[3], skips)
        print("build", spec, size, round(ns / 1e9, 4), skips[i] if empty else "-")
    filters = re.findall(r"^weight filter centers=(\d+) rejected=(\d+)$", log, re.M)
    require(filters == [("2789336", "32379"), ("6446811", "2917")] * 2, filters)


def replay(label, modes, answers, passes=None):
    rows = audit.reader(ROOT / (label + ".tsv"))
    width = len(modes)
    keys = list(answers)
    require(len(rows) == len(keys) * width * (passes or width), label)
    for i, r in enumerate(rows):
        request, pos = divmod(i, width)
        trial, j = divmod(request, len(keys))
        mode = modes[(trial + j + pos) % width]
        require(
            (r["trial"], r["pos"], r["key"], r["mode"])
            == (str(trial), str(pos), keys[j], mode),
            r,
        )
        if label == "tight":
            require(
                r["state"] == "error"
                and int(r["ns"]) >= 2_000_000_000
                and int(r["spill"]) == 0,
                r,
            )
            require(
                0 < int(r["rows"]) < int(answers[keys[j]][0])
                and 0 < int(r["first_ns"]) <= int(r["ns"]),
                r,
            )
            require(re.fullmatch("[0-9a-f]{64}", r["sha256"]), r)
        else:
            audit.verify_row(r, answers[keys[j]])
            require(int(r["ns"]) <= 120_000_000_000, r)
        peak = (
            57192
            if label == "absence"
            else 103008
            if mode.startswith(("point", "both", "fused"))
            else 106272
        )
        require(0 < int(r["peak"]) <= peak, r)
    for mode in modes:
        group = [r for r in rows if r["mode"] == mode]
        log, rss = audit.trace(label + "-" + mode, ROOT)
        require(
            re.findall(r"^(multiple_bgps/\d+) query timed out$", log, re.M)
            == [r["key"] for r in group if r["state"] == "error"],
            mode,
        )
        if label == "absence":
            measure(log, mode.startswith("empty"))
        else:
            require("measure " not in log and "weight filter" not in log, mode)
        secs = sum(int(r["ns"]) for r in group) / 1e9
        ok = sum(r["state"] == "ok" for r in group)
        print(
            label,
            mode,
            ok,
            len(group),
            round(secs, 4),
            round(ok / secs, 5),
            rss,
            max(int(r["peak"]) for r in group),
        )
    for key in keys:
        times = []
        for mode in modes:
            batch = [r for r in rows if r["key"] == key and r["mode"] == mode]
            first = median(int(r["first_ns"]) for r in batch) / 1e6
            times.append(median(int(r["ns"]) for r in batch) / 1e6)
            print(
                key,
                mode,
                round(first, 4),
                round(times[-1], 4),
                [int(r["rows"]) for r in batch],
            )
        if width == 4 and label != "tight":
            one, split, point, both = times
            print(
                key,
                "speedup",
                round(one / both, 4),
                "interaction",
                round(one * both / (split * point), 4),
            )


if __name__ == "__main__":
    base = audit.reference(audit.PREV, [435, 151])
    replay("absence", ["one-1024", "empty-1024"], base)
    for label in ("combined", "tight"):
        replay(label, FACTORS, base)
    replay("extra", FACTORS, audit.reference(audit.ROOT, audit.EXTRA))
    lease = ["both-4096", "fused-4096"]
    extra = audit.reference(audit.ROOT, audit.EXTRA)
    replay("transfer", lease, extra)
    replay("fused", lease, base)
    key = "multiple_bgps/357"
    replay("repeat", lease, {key: extra[key]}, passes=12)
