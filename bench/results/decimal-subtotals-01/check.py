"""Reconcile exact decimal proofs and all reader rounds."""

import csv
from decimal import Decimal
from pathlib import Path
from statistics import median
import sys
import json
import zipfile
from oracle import reference

if not __debug__:
    raise RuntimeError("enable assertions")
here = Path(__file__).resolve().parent
facts = json.loads((here / "oracle.json").read_text())
if len(sys.argv) > 1:
    assert reference(Path(sys.argv[1])) == facts


def overflow(number):
    digits = Decimal(number).normalize().as_tuple()
    return (
        int("".join(map(str, digits.digits))) * 10 ** max(digits.exponent, 0) >= 2**96
    )


def check(phase, read):
    print(phase)
    answers = {}
    for mode in ["general", "split", "totals"]:
        builds = []
        rss = []
        lat = {}
        warm = []
        first = []
        for trial in [0] if mode == "general" else [1, 2, 3, 4]:
            name = f"{trial}-{mode}"
            log = read(name + ".log").splitlines()
            head = log[0].split()
            builds.append(int(head[1]) / 1e6)
            assert int(head[3]) == (1430272 if mode == "totals" else 0)
            rss.append(
                int(
                    next(
                        row.split()[0]
                        for row in log
                        if "maximum resident set size" in row
                    )
                )
            )
            trace = {}
            for line in log:
                if line.startswith("trace "):
                    _, p, i, op, used = line.split()
                    assert used in {"true", "false"}
                    trace[p, int(i), op] = used == "true"
            assert len(trace) == (54 if mode == "totals" else 0)
            seen = set()
            for arm, p, i, op, j, t, v in csv.reader(read(name + ".csv").splitlines()):
                key = p, int(i), op
                assert arm == mode and op in {"SUM", "AVG"} and 0 <= int(i) < 9
                assert (key, int(j)) not in seen and 0 <= int(j) < (
                    1 if mode == "general" else 5
                )
                seen.add((key, int(j)))
                fact = facts[p][int(i)]
                fail = overflow(fact["SUM"])
                assert v == "" if fail else Decimal(v) == Decimal(fact[op]), (
                    key,
                    v,
                    fact,
                )
                assert answers.setdefault(key, v) == v
                if mode == "totals":
                    assert trace[key] == (
                        fact["mass"] < 2**96 or (phase != "initial" and fail)
                    )
                time = int(t) / 1000
                assert time > 0
                if int(j):
                    warm.append(time)
                    lat.setdefault(key, []).append(time)
                else:
                    first.append(time)
            assert len(seen) == (54 if mode == "general" else 270)
        print(
            mode,
            "median build ms",
            round(median(builds), 3),
            "rss",
            int(median(rss)),
            "first us",
            round(median(first), 3),
        )
        if warm:
            assert len(lat) == 54 and all(len(a) == 16 for a in lat.values())
            print(
                "warm us",
                round(median(warm), 3),
                "mean packet ms",
                round(sum(warm) / 16000, 3),
            )
            for group in ["nonempty", "empty", "unbound", "all"]:

                def category(k):
                    if answers[k] == "":
                        return "unbound"
                    return "nonempty" if facts[k[0]][k[1]]["rows"] else "empty"

                chosen = sorted(
                    v
                    for k, times in lat.items()
                    if group == "all" or category(k) == group
                    for v in times
                )
                print(
                    group,
                    "queries",
                    len(chosen) // 16,
                    "warm median/p95/p99 us",
                    round(median(chosen), 3),
                    *[round(chosen[(len(chosen) * p - 1) // 100], 3) for p in (95, 99)],
                    "mean packet ms",
                    round(sum(chosen) / 16000, 5),
                    "q/s",
                    round(1e6 * len(chosen) / sum(chosen), 1),
                )
            for p in facts:
                for op in ["SUM", "AVG"]:
                    times = [
                        v
                        for k, times in lat.items()
                        if k[0] == p and k[2] == op
                        for v in times
                    ]
                    print(
                        p,
                        op,
                        "median us",
                        round(median(times), 3),
                        "max us",
                        round(max(times), 3),
                    )
    assert len(answers) == 54 and sum(v == "" for v in answers.values()) == 4


if len(sys.argv) > 2:
    check(sys.argv[2], lambda name: Path(name).read_text())
else:
    for phase in ["initial", "middle", "concurrent", "final"]:
        with zipfile.ZipFile(here / (phase + ".zip")) as archive:
            check(phase, lambda name: archive.read(name).decode())
