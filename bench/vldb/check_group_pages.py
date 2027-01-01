"""Recompute page coverage, answer agreement and strict paired throughput."""
import csv
import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results" / "embedded-star-pages-01"
FOCUS = "126 151 357 168 167 435 638-rev 144"
ROUTE = "286-rev 216 280 371 253"
PAGES = {"first": 10, "second": 10, "tail": 100, "beyond": 1}


def read(name):
    with (ROOT / (name + ".tsv")).open() as file:
        return list(csv.DictReader(file, delimiter="\t"))


def panels():
    for stage, old, new in [(1647, "off", "prefix"), (1648, "prefix", "bounded"),
                            (1649, "bounded", "demand")]:
        modes = ["base-" + old, "base-" + new, "decode-" + new]
        yield stage, "full", 1024, modes[::-1] if stage == 1648 else modes, 1, None
        if stage == 1647:
            yield stage, "capacity", 16384, ["large-off", "large-prefix"], 1, None
            yield stage, "deep", 1024, modes[:0:-1], 1, None
            yield stage, "cross", 1024, modes[::-1], 3, FOCUS
        elif stage == 1648:
            yield stage, "deep", 128, modes, 1, None
            yield stage, "tight", 64, modes, 1, None
            yield stage, "route", 1024, ["base-adaptive", "base-cache"], 5, ROUTE
        else:
            yield stage, "cross", 1024, modes[::-1], 5, ROUTE
            yield stage, "deep", 1024, modes[1::-1], 1, None
            yield stage, "tight", 64, modes[1::-1], 1, None
            yield stage, "normal", 1024, modes[1::-1], 5, None
            yield stage, "low", 64, modes[:2], 5, None


def audit(keys):
    expected = {(str(s), page, k) for s in range(1647, 1650) for page in PAGES for k in keys}
    answers = {}
    for r in read("audit"):
        page, k = r["page"], r["key"]
        expected.remove((r["stage"], page, k))
        digest, answer = r["iri_sha256"], r["answer"]
        if not re.fullmatch("[a-f0-9]{64}", digest) or not 0 <= int(r["rows"]) <= PAGES[page]:
            raise ValueError(r)
        if k.endswith("/638-rev"):
            if answer != digest:
                raise ValueError(r)
        elif not re.fullmatch(r["rows"] + ":" + r["total"] + ":[a-f0-9]{64}", answer):
            raise ValueError(r)
        pair = digest, answer
        if answers.setdefault((page, k), pair) != pair:
            raise ValueError(r)
    if expected:
        raise ValueError(expected)
    return answers


def summarize(label, sample):
    states = Counter(r["state"] for r in sample)
    elapsed = sum(int(r["ns"]) for r in sample)
    print(label, dict(states), round(states["ok"] * 1e9 / elapsed, 3),
          max(int(r["peak"]) for r in sample))


def main():
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    keys = [r["key"] for r in read("queries")]
    if len(keys) != len(set(keys)) or len(keys) != 29:
        raise ValueError(keys)
    answers = audit(keys)
    records = defaultdict(list)
    for r in read("observations"):
        records[int(r["stage"]), r["panel"], r["mode"]].append(r)
    for stage, panel, kib, modes, repeats, subset in panels():
        roster = ["multiple_bgps/" + k for k in subset.split()] if subset else keys
        for i, mode in enumerate(modes):
            label = stage, panel, mode + "-1024"
            sample = records.pop(label)
            order = [(t, k, (i-t-j) % len(modes)) for t in range(repeats)
                     for j, k in enumerate(roster)]
            if [(int(r["trial"]), r["key"], int(r["pos"])) for r in sample] != order:
                raise ValueError(label)
            for r in sample:
                if not 0 < int(r["peak"]) <= kib*1024 or int(r["spill"]) or int(r["ns"]) <= 0:
                    raise ValueError(r)
                if r["state"] == "ok":
                    pair = answers["tail" if panel == "deep" else "first", r["key"]]
                    stream = mode.startswith("decode-") or mode == "large-prefix"
                    if r["answer"] != pair[int(stream)] or int(r["ns"]) > 2_000_000_000:
                        raise ValueError(r)
                elif r["state"] not in ("memory", "timeout") or r["answer"] != "-":
                    raise ValueError(r)
            summarize(label, sample)
            if panel in ("low", "normal"):
                other = [r for r in sample if not r["key"].endswith("/253")]
                summarize("except 253", other)
                summarize("except 253 and first round", [r for r in other if int(r["trial"])])
    if records:
        raise ValueError(records.keys())


if __name__ == "__main__":
    main()
