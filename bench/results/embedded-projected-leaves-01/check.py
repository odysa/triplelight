"""Audit ordered ID streams against a lexical multiset reference. Retain partial failures."""

import csv
import re
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parent
graph = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"
keys = ["multiple_bgps/435", "multiple_bgps/151"]
counts = dict(zip(keys, [2828922, 15860639]))
answers = {}


def require(ok, context):
    if not ok:
        raise ValueError(context)


def read(name):
    return (root / name).read_text()


def rows(label):
    return list(csv.DictReader(read(label + ".tsv").splitlines(), delimiter="\t"))


def process(name):
    log = read(name + ".err")
    require(
        "sha256=" + graph + "\tedges=1253567798" in log and "panicked" not in log, name
    )
    (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
    return int(rss)


def check(row):
    require(0 < int(row["peak"]) <= 1 << 20 and int(row["spill"]) == 0, row)
    require(0 <= int(row["first_ns"]) <= int(row["ns"]) and int(row["ns"]) > 0, row)
    require(re.fullmatch("[0-9a-f]{64}", row["sha256"]), row)
    key = row["key"]
    if row["state"] == "ok":
        require(int(row["rows"]) == counts[key] and int(row["first_ns"]) > 0, row)
        require(row["sha256"] == answers[key], row)
    else:
        require(row["state"] == "error" and 0 <= int(row["rows"]) <= counts[key], row)


def audit():
    require(read("counts").splitlines() == ["0 15860639", "1 2828922"], "HDT counts")
    process("audit")
    verified = rows("audit")
    require([r["key"] for r in verified] == keys, "audit roster")
    for row in verified:
        key = row["key"]
        n = key.split("/")[1]
        digest = read(n + ".ref.sha")
        require(
            re.fullmatch(r"[0-9a-f]{64}\n", digest) and digest == read(n + ".out.sha"),
            key,
        )
        require(row["state"] == "ok", row)
        answers[key] = row["sha256"]
        check(row)


def report(label, modes, repeats, deadline):
    data = rows(label)
    require(len(data) == len(keys) * len(modes) * repeats, label)
    for i, row in enumerate(data):
        request, pos = divmod(i, len(modes))
        trial, j = divmod(request, len(keys))
        mode = modes[(trial + j + pos) % len(modes)]
        require(
            (row["trial"], row["pos"], row["mode"], row["key"])
            == (str(trial), str(pos), mode, keys[j]),
            row,
        )
        check(row)
    for mode in modes:
        rss = process(label + "-" + mode)
        selected = [r for r in data if r["mode"] == mode]
        log = read(label + "-" + mode + ".err")
        timeouts = re.findall(r"^(multiple_bgps/\d+) query timed out$", log, re.M)
        require(timeouts == [r["key"] for r in selected if r["state"] == "error"], mode)
        for r in selected:
            require((r["state"] == "ok") == (label == "complete"), r)
            if label == "tight":
                require(
                    int(r["ns"]) >= deadline * 10**9
                    and int(r["rows"]) < counts[r["key"]],
                    r,
                )

        def complete(r):
            return r["state"] == "ok" and int(r["ns"]) <= deadline * 10**9

        ok = sum(map(complete, selected))
        elapsed = sum(int(r["ns"]) for r in selected) / 1e9
        print(
            label,
            mode,
            ok,
            len(selected),
            round(elapsed, 3),
            round(ok / elapsed, 4),
            rss,
            max(int(r["peak"]) for r in selected),
        )
        for key in keys:
            group = [r for r in selected if r["key"] == key]
            done = [int(r["ns"]) / 1e6 for r in group if complete(r)]
            print(
                key,
                len(done),
                round(median(done), 3) if done else "-",
                [int(r["rows"]) for r in group],
            )


if __name__ == "__main__":
    audit()
    for label, deadline in [("complete", 120), ("tight", 2)]:
        report(label, ["one-1024", "short-1024", "one-4096"], 3, deadline)
