"""Replay the full corpus schedule and outcome accounting. No query text needed."""

import csv
from collections import Counter
import hashlib
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
MODES = ["both", "either"]
SIZES = {
    "single_bgps": 280,
    "multiple_bgps": 681,
    "opts": 498,
    "paths": 660,
    "c2rpqs": 539,
}
GRAPH = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"
STATES = "ok timeout late invalid memory storage error unsupported syntax".split()


def require(condition, context):
    if not condition:
        raise ValueError(context)


def roster():
    keys = [f"{c}/{n}" for c, k in SIZES.items() for n in range(1, k + 1)]
    keys.sort(key=lambda s: hashlib.sha256(s.encode()).digest())
    digest = hashlib.sha256("".join(k + "\n" for k in keys).encode()).hexdigest()
    require(
        digest == "66af549a23bbdaefd2bab8f43031ef6048517803ce8843a5c067358e3b148b46",
        digest,
    )
    return keys


def ledger(mode, keys, complete):
    text = (ROOT / f"full-{mode}.err").read_text()
    require(text.startswith(f"degree-open\tsha256={GRAPH}\tedges=1253567798\t"), mode)
    requests = []
    events = []
    for line in text.splitlines():
        if line.startswith("request "):
            requests.append(line.split()[1])
        if line.startswith("guard "):
            require(mode == "either" and requests, line)
            if len(requests) <= len(keys):
                events.append((requests[-1], line))
    require(requests[: len(keys)] == keys, (mode, "requests"))
    if complete:
        require(requests == keys and "panicked" not in text, mode)
        (rss,) = re.findall(r"(\d+)  maximum resident set size", text)
        print(mode, "process RSS", rss)
    return events


def read(complete=True):
    keys = roster()
    data = list(
        csv.DictReader((ROOT / "full.tsv").read_text().splitlines(), delimiter="\t")
    )
    if complete:
        require(len(data) == 2 * len(keys), "missing requests")
    else:
        data = data[: len(data) // 2 * 2]
        keys = keys[: len(data) // 2]
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["mode"], r["key"])
            == (str(j), str(pos), MODES[(j + pos) % 2], keys[j]),
            r,
        )
        require(r["state"] in STATES and r["path"] in ("star", "general"), r)
        require(0 <= int(r["peak"]) <= 16 << 20 and int(r["spill"]) >= 0, r)
        require(0 <= int(r["first_ns"]) <= int(r["ns"]) and int(r["ns"]) > 0, r)
        require(
            int(r["rows"]) >= 0
            and re.fullmatch("[0-9a-f]{64}", r["sha256"])
            and re.fullmatch("[0-9a-f]{32}", r["bag"]),
            r,
        )
        if r["state"] == "ok":
            require(
                int(r["ns"]) <= 2_000_000_000
                and (int(r["rows"]) > 0) == (int(r["first_ns"]) > 0),
                r,
            )
        if r["state"] == "late":
            require(int(r["ns"]) > 2_000_000_000, r)
    arms = {m: [r for r in data if r["mode"] == m] for m in MODES}
    events = {m: ledger(m, keys, complete) for m in MODES}
    return arms, events["either"]


def summary(rows):
    if not rows:
        return
    ok = [r for r in rows if r["state"] == "ok"]
    ms = sorted(int(r["ns"]) / 1e6 for r in ok)
    elapsed = sum(int(r["ns"]) for r in rows) / 1e9
    quantiles = (
        [round(ms[math.ceil(q * len(ms)) - 1], 3) for q in (0.50, 0.95, 0.99)]
        if ok
        else []
    )
    print(
        len(rows),
        dict(sorted(Counter(r["state"] for r in rows).items())),
        round(elapsed, 3),
        round(len(ok) / elapsed, 4),
        quantiles,
        max(int(r["peak"]) for r in rows),
        max(int(r["spill"]) for r in rows),
    )


def report(arms, events, complete):
    for mode, rows in arms.items():
        print(mode, end=" ")
        summary(rows)
        if complete:
            for k in SIZES:
                print(k, end=" ")
                summary([r for r in rows if r["key"].startswith(k + "/")])
            for path in ("star", "general"):
                print(path, end=" ")
                summary([r for r in rows if r["path"] == path])
            print(
                "nonempty completed with zero reservation",
                sum(
                    r["state"] == "ok" and int(r["rows"]) > 0 and r["peak"] == "0"
                    for r in rows
                ),
            )
    pairs = Counter()
    for a, b in zip(*arms.values(), strict=True):
        if a["state"] == b["state"] == "ok":
            if a["rows"] != b["rows"] or a["bag"] != b["bag"]:
                kind = "disagree"
            elif a["sha256"] != b["sha256"]:
                kind = "order"
            else:
                kind = "identical"
        elif a["state"] == "ok":
            kind = "lost"
        elif b["state"] == "ok":
            kind = "gained"
        else:
            kind = "both_failed"
        pairs[kind] += 1
        if kind in ("order", "disagree") or (complete and kind in ("gained", "lost")):
            print(kind, a["key"], a["state"], b["state"])
    print("paired", dict(sorted(pairs.items())))
    print("guard", dict(sorted(Counter(line.split()[1] for _, line in events).items())))
    for k, line in events:
        if complete or "hit" in line or "publish" in line:
            print(k, line)


if __name__ == "__main__":
    complete = "--live" not in sys.argv
    report(*read(complete), complete)
