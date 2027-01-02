"""Compare counted and ordered ID results, including isolated failures."""

import csv
from pathlib import Path
from collections import Counter
from statistics import median
import re

GRAPH = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"


def require(condition, context):
    if not condition:
        raise ValueError(context)


def rows(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def log(path, keys):
    s = Path(path + ".err").read_text()
    require(
        s.startswith("degree-open\tsha256=" + GRAPH + "\tedges=1253567798\t")
        and "panicked" not in s,
        path,
    )
    for name in ["request", "account", "delivery"]:
        require(re.findall(rf"^{name} (\S+)", s, re.M) == keys, path)
    (rss,) = re.findall(r"(\d+)  maximum resident set size", s)
    return s, rss


def check(r, known, counts, seconds):
    require(r["path"] == "star" and r["state"] in ("ok", "timeout", "memory"), r)
    require(0 <= int(r["first_ns"]) <= int(r["ns"]) and 0 <= int(r["peak"]) <= 2**24, r)
    k = r["key"]
    if r["state"] == "ok":
        require(int(r["ns"]) <= seconds * 10**9, r)
        if k in counts:
            require(counts[k] == r["rows"], k)
        result = r["rows"], r["bag"], r["sha256"]
        require(known.setdefault(k, result) == result, k)


def trace(name, counts, known):
    data = rows(name + ".tsv")
    keys = list(counts)
    require([r["key"] for r in data] == keys, name)
    s, rss = log(name, keys)
    print(name, rss)
    for r, part in zip(data, s.split("\nrequest ")[1:], strict=True):
        check(r, known, counts, 12)
        notes = re.findall(r"^band_leaf (.*)$", part, re.M)
        print(
            r["key"],
            r["state"],
            r["rows"],
            round(int(r["ns"]) / 1e6, 3),
            r["peak"],
            notes,
        )


def summary(part):
    t = sum(int(r["ns"]) for r in part) / 1e9
    states = Counter(r["state"] for r in part)
    return (
        sorted(states.items()),
        round(t, 4),
        round(states["ok"] / t, 4),
        max(int(r["peak"]) for r in part),
    )


def run(label, keys, counts, known):
    data = rows(label + ".tsv")
    modes = ["off", "demand"]
    require(len(data) == 2 * len(keys), label)
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        flip = j // 4 if label == "repeat" else 0
        require(
            (r["index"], r["pos"], r["key"], r["mode"])
            == (str(j), str(pos), keys[j], modes[(j + pos + flip) % 2]),
            r,
        )
        check(r, known, counts, 2)
    parts = []
    for m in modes:
        _, rss = log(label + "-" + m, keys)
        part = [r for r in data if r["mode"] == m]
        parts.append(part)
        print(label, m, *summary(part), rss)
        if label == "repeat":
            for k in counts:
                group = [r for r in part if r["key"] == k]
                print(
                    k,
                    *summary(group),
                    round(median(int(r["ns"]) for r in group) / 1e6, 3),
                )
    pairs = list(zip(*parts, strict=True))
    print(sorted(Counter((x["state"], y["state"]) for x, y in pairs).items()))
    for i, (a, b) in enumerate(pairs):
        if a["state"] != b["state"]:
            print(i, a["key"], a["state"], b["state"], a["rows"], b["rows"])
    if label == "panel":
        for increased in (True, False):
            group = [
                (a, b)
                for a, b in pairs
                if (int(b["peak"]) > int(a["peak"])) == increased
            ]
            print("increased", increased, len(group))
            for part in zip(*group, strict=True):
                print(*summary(part))


def main():
    prior = [
        r
        for r in rows("../embedded-band-full-01/full.tsv")
        if r["key"].startswith("multiple_bgps/")
        and r["mode"] == "defer"
        and r["path"] == "star"
    ]
    keys = [r["key"] for r in prior]
    require(len(keys) == len(set(keys)) == 240, "roster")
    counts = dict(
        line.split() for line in Path("lexical/counts.txt").read_text().splitlines()
    )
    require(
        list(counts) == ["multiple_bgps/" + str(x) for x in (385, 282, 283, 122)],
        "cases",
    )
    known = {}
    for r in prior:
        check(r, known, counts, 2)
    for name in ["pilot/off", "pilot/full", "pilot/hot", "off", "demand"]:
        trace(name, counts, known)
    run("panel", keys, counts, known)
    run("repeat", list(counts) * 5, counts, known)
    (dump,) = rows("lexical/check.tsv")
    require(dump["key"] == "multiple_bgps/283" and dump["state"] == "ok", dump)
    check(dump, known, counts, 240)
    s, _ = log("lexical/check", [dump["key"]])
    require(re.search(r"^band_leaf .*served=[1-9]\d*$", s, re.M), "inactive")
    a, b = Path("lexical/bags.sha256").read_text().splitlines()
    require(
        a.split()[0] == b.split()[0] and re.fullmatch("[a-f0-9]{64}", a.split()[0]),
        "lexical",
    )
    print("lexical", dump["key"], dump["rows"], a.split()[0])


if __name__ == "__main__":
    main()
