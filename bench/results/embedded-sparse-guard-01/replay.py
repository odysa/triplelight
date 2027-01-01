"""Validate sparse intersections and earlier failed guard admission."""

import importlib.util
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "layout", ROOT.parent / "embedded-bridge-layout-01" / "verify.py"
)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
require = audit.require
keys = [357, *range(9001, 9008)]


def load_answers():
    original = audit.reference(audit.ROOT, audit.EXTRA)
    family = audit.reference(ROOT, keys)
    require(family["multiple_bgps/357"] == original["multiple_bgps/357"], "357")
    dense = audit.reference(audit.PREV, [435, 151])
    (row,) = audit.reader(ROOT / "dense.tsv")
    require(row["key"] == "multiple_bgps/151", row)
    audit.verify_row(row, dense[row["key"]])
    for name in ("audit", "dense"):
        log, rss = audit.trace(name, ROOT)
        counter = re.findall(
            r"^centers rows=(\d+) used=(\d+) paid=(\d+) replays=(\d+)$", log, re.M
        )
        print(name, counter, rss)
        if name == "audit":
            require(len(counter) == 8, name)
            require(counter[0][:3] == ("1221", "4093", "4197"), name)
            require(log.count("role pivot guard=9181487 role=13789505") == 1, name)
            require(
                re.findall(r"^publish peak=(\d+)$", log, re.M) == ["72253"] * 8, name
            )
            for i, (rows, used, paid, replays) in enumerate(counter):
                require(
                    int(rows) == 1221
                    and 0 < int(used) <= 65536
                    and int(paid) >= int(used)
                    and int(replays) == i,
                    name,
                )
                require(counter[0][:3] == counter[i][:3], name)
        else:
            require(counter == [("0", "0", "0", "0")], name)
    return family


def panel(label, answers, modes, passes):
    data = audit.reader(ROOT / (label + ".tsv"))
    roster = list(answers)
    require(len(data) == len(roster) * len(modes) * passes, label)
    for i, r in enumerate(data):
        request, pos = divmod(i, len(modes))
        trial, j = divmod(request, len(roster))
        kind = modes[(trial + j + pos) % len(modes)]
        require(
            (r["trial"], r["pos"], r["mode"], r["key"])
            == (str(trial), str(pos), kind + "-4096", roster[j]),
            r,
        )
        if r["state"] == "ok":
            audit.verify_row(r, answers[r["key"]])
        else:
            require(
                r["state"] == "error"
                and label == "deadline"
                and int(r["ns"]) >= 2_000_000_000,
                r,
            )
            require(
                0 <= int(r["rows"]) <= int(answers[r["key"]][0])
                and int(r["spill"]) == 0,
                r,
            )
            require(
                0 <= int(r["first_ns"]) <= int(r["ns"])
                and re.fullmatch("[0-9a-f]{64}", r["sha256"]),
                r,
            )
        require(0 < int(r["peak"]) <= 1 << 20, r)
    for mode in modes:
        group = [r for r in data if r["mode"] == mode + "-4096"]
        log, rss = audit.trace(label + "-" + mode + "-4096", ROOT)
        require(
            re.findall(r"^(multiple_bgps/\d+) query timed out$", log, re.M)
            == [r["key"] for r in group if r["state"] == "error"],
            mode,
        )
        if label == "trace":
            require(log.count("role pivot guard=9181487 role=13789505") == passes, mode)
            require(
                log.count("semijoin bytes=0 covered=0 skipped=0 reused=0") == passes,
                mode,
            )
        limit = 2 if label == "deadline" else 120
        ok = sum(r["state"] == "ok" and int(r["ns"]) <= limit * 10**9 for r in group)
        times = [int(r["ns"]) / 1e6 for r in group]
        print(
            label,
            mode,
            ok,
            len(times),
            round(sum(times), 3),
            round(ok * 1000 / sum(times), 3),
            rss,
            max(int(r["peak"]) for r in group),
        )
        print(
            "first ms",
            round(times[0], 3),
            "remaining median ms",
            round(median(times[1:]), 3),
        )
        if len(roster) > 1:
            print(
                "first use of seven new leaves ms",
                round(sum(times[1:8]), 3),
                "second pass ms",
                round(sum(times[8:]), 3),
            )


if __name__ == "__main__":
    answers = load_answers()
    for label in ("family", "deadline"):
        panel(label, answers, ["both", "sparse"], 2)
    for label, n in (("trace", 2), ("warm", 6)):
        panel(label, dict(list(answers.items())[:1]), ["both", "reject", "mask"], n)
