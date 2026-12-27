"""Validate the fixed public projection and print the derived tables."""
import hashlib
import json
import math
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
EVIDENCE = "d50bf45f1680367ea69dd8df505353e9c80ba9868b7b32a32ebd50111915e10e"
ROSTER = (("embedded", 1), ("http", 1), ("http", 2))
ARMS = "TL OX OX TL OX TL TL OX".split()
PHASES = ("first", "repeat")


def require(test, issue):
    if not test:
        raise ValueError(issue)


def load():
    raw = (HERE / "evidence.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == EVIDENCE, "changed evidence")
    return json.loads(raw)


def validate(data):
    require(set(data) == {"schema", "gate_reference", "count_reference", "attempts"}
            and data["schema"] == 1, "format")
    ref = data["count_reference"]
    require(data["gate_reference"] == 53375 and len(ref) == 15 and ref.count(0) == 2
            and all(type(n) is int and n >= 0 for n in ref), "oracle")
    for trial, target in zip(data["attempts"], ROSTER, strict=True):
        require(set(trial) == {"api", "attempt", "failure", "starts"}
                and (trial["api"], trial["attempt"]) == target, "attempt order")
        failed = target == ("http", 1)
        require(trial["failure"] == ("listener ownership" if failed else None), "failure ledger")
        for i, (start, arm) in enumerate(zip(trial["starts"], ARMS, strict=True)):
            require(set(start) == {"slot", "arm", "block", "order", "status", "exits",
                                   "gate", "first", "repeat"}, "fields")
            order = "forward" if i < 4 else "reverse"
            require((start["slot"], start["arm"], start["block"], start["order"])
                    == (i, arm, i // 2, order), "start assignment")
            expected = ("failed" if i == 0 else "blocked") if failed else "ok"
            require(start["status"] == expected and start["exits"] ==
                    {"failed": [0, 1], "blocked": [], "ok": [0, 0]}[expected], "worker exits")
            require(len(start["first"]) == len(start["repeat"]) == 15, "slot denominator")
            cells = [start["gate"]] + start["first"] + start["repeat"]
            answers = [data["gate_reference"]] + 2 * (ref if i < 4 else ref[::-1])
            for cell, answer in zip(cells, answers, strict=True):
                if failed:
                    require(cell is None, "unserved slot acquired a result")
                else:
                    require(type(cell) is list and len(cell) == 2
                            and all(type(v) is int for v in cell) and cell[0] > 0
                            and cell[1] == answer, "duration or count mismatch")


def dist(values):
    ordered = sorted(values)
    return [ordered[(len(values) * p - 1) // 100] for p in (50, 95, 99)]


def clocks(starts, arm, phase):
    return [cell[0] for start in starts if start["arm"] == arm for cell in start[phase]]


def comparisons(starts, phase):
    groups = []
    for i in range(4):
        block = starts[2*i:2*i+2]
        tl, ox = (clocks(block, arm, phase) for arm in ("TL", "OX"))
        pairs = list(zip(tl, ox, strict=True))
        groups.append(dict(geo=math.exp(math.fsum(math.log(y/x) for x, y in pairs)/len(pairs)),
                           sums=sum(ox)/sum(tl), tl=sum(x < y for x, y in pairs),
                           ox=sum(x > y for x, y in pairs), ties=sum(x == y for x, y in pairs),
                           exceptions=[(j+1, j+1 if i < 2 else 15-j, x, y)
                                       for j, (x, y) in enumerate(pairs) if x > y]))
    return groups


def report(data):
    validate(data)
    ledger, latency, paired, orders, changes, exceptions = [], [], [], [], [], []
    for trial in data["attempts"]:
        label = ("Python" if trial["api"] == "embedded" else "HTTP") + " " + str(trial["attempt"])
        starts = trial["starts"]
        ok, failed, blocked = [sum(r["status"] == s for r in starts) for s in ("ok", "failed", "blocked")]
        gates = sum(r["gate"] is not None for r in starts)
        graded = sum(v is not None for r in starts for p in PHASES for v in r[p])
        ledger.append([label, ok, failed, blocked, gates, len(starts)-gates, graded, 240-graded])
        if failed or blocked:
            continue
        for p in PHASES:
            for arm in ("TL", "OX"):
                ts = clocks(starts, arm, p)
                latency.append([label, p, arm, len(ts), *[f"{v/1000:.3f}" for v in dist(ts)],
                                f"{sum(ts)/1e6:.3f}", f"{1e9*len(ts)/sum(ts):,.2f}"])
            groups = comparisons(starts, p)
            paired.append([label, p, f"{median(r['geo'] for r in groups):.3f}",
                           f"{median(r['sums'] for r in groups):.3f}",
                           *[sum(r[key] for r in groups) for key in ("tl", "ox", "ties")]])
            for i, g in enumerate(groups):
                for position, index, tl, ox in g["exceptions"]:
                    exceptions.append([label, p, i, position, index, f"{tl/1000:.3f}", f"{ox/1000:.3f}"])
            orders.append([label, p, *[f"{r['geo']:.3f}" for r in groups]])
        for arm in ("TL", "OX"):
            a, b = [clocks(starts, arm, p) for p in PHASES]
            count = sum(y < x for x, y in zip(a, b, strict=True))
            ties = sum(y == x for x, y in zip(a, b, strict=True))
            changes.append([label, arm, count, len(a)-count-ties, ties, f"{sum(a)/sum(b):.3f}"])

    lines = ["# Sparse COUNT pilot results", "",
             "TL denotes TripleLight. OX denotes Oxigraph. Each interface and attempt stays separate.", ""]
    def table(heading, headers, rows):
        lines.extend(["## " + heading, "", "| " + " | ".join(headers) + " |",
                      "|---" + "|---" * (len(headers)-1) + "|"])
        for row in rows:
            require(len(row) == len(headers), "table width")
            lines.append("| " + " | ".join(map(str, row)) + " |")
        lines.append("")

    table("All assignments", ["Attempt", "OK starts", "Failed", "Blocked", "Exact gates",
          "Ungraded gates", "Exact SELECTs", "Ungraded SELECTs"], ledger)
    lines.extend(["HTTP 1 failed during listener verification before its gate. The other seven starts were blocked.",
                  "No response differed from the reference. Only complete attempts contribute timings.", ""])
    table("Service duration and derived rate", ["Attempt", "Sweep", "Arm", "Calls", "p50 µs",
          "p95 µs", "p99 µs", "Sum ms", "Calls per service second"], latency)
    lines.extend(["Nearest ranks are 30, 57 and 60 of 60. Here p99 equals the largest observation.",
                  "Rate divides the call count by summed service time. Setup and time between calls are excluded.", ""])
    table("Paired OX to TL duration ratios", ["Attempt", "Sweep", "Median geometric ratio",
          "Median ratio of sums", "TL lower", "OX lower", "Ties"], paired)
    lines.extend(["The primary estimate is the median of four block geometric means of 15 paired ratios.",
                  "The next column takes the median of four within-block ratios of total duration.",
                  "Ratios above one favor TL. The last three columns count matched positions.", ""])
    table("Block geometric ratios in execution order", ["Attempt", "Sweep", "0 TL first forward",
          "1 OX first forward", "2 OX first reverse", "3 TL first reverse"], orders)
    table("Within-start repeat comparisons", ["Attempt", "Arm", "Repeat lower", "Repeat higher", "Ties",
          "First sum divided by repeat sum"], changes)
    table("All matched positions with lower OX duration", ["Attempt", "Sweep", "Block", "Position",
          "Forward index", "TL µs", "OX µs"], exceptions)
    lines.append("Positions and forward indices start at one. Blocks start at zero.")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(report(load()), end="")
