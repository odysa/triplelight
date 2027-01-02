from pathlib import Path
import re
import csv
import sys


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


ref = {
    r["key"]: r
    for r in read(Path(sys.argv[1]) / "transfer/relaxed.tsv")
    if r["arm"] == "directed"
}
assert len(ref) == 8
fixed = Path.cwd().name == "split"
cycles = 5 if fixed else 3
second = "small" if fixed else "single"
arms = ["short", second, "bands", "both"]
cost = {}
observed = []
for t in range(4):
    rows = read(f"run{t}.tsv")
    assert len(rows) == 32 * cycles
    for j, r in enumerate(rows):
        i, p = divmod(j, 4)
        key = list(ref)[i % 8]
        assert (int(r["index"]), int(r["pos"]), r["arm"], r["key"]) == (
            i,
            p,
            arms[(i + p + t) % 4],
            key,
        )
        assert (
            r["state"] in ("ok", "timeout")
            and r["spill"] == "0"
            and int(r["peak"]) <= 16 << 20
        )
        if r["state"] == "ok":
            assert all(r[k] == ref[key][k] for k in ("rows", "sha256", "bag"))
        else:
            assert int(r["rows"]) <= int(ref[key]["rows"])
            print("timeout", t, i, r["arm"], key, r["rows"])
        observed.append((t, i, r))
    for arm in arms:
        log = Path(f"run{t}-{arm}.err").read_text()
        assert re.findall(r"^request (.*)$", log, re.M) == list(ref) * cycles
        charge = int(re.search(r"charge=(\d+)", log)[1])
        extra = {
            "short": 0,
            "small": 8 << 20,
            "single": 16 << 20,
            "bands": 16 << 20,
            "both": 13244552,
        }[arm]
        if fixed:
            assert charge + extra <= 128 << 20, (arm, charge)
            print("reserved", arm, charge + extra)
        times = re.findall(
            r"packed columns=2 heap=13242076 build_heap=13244552 ns=(\d+)", log
        )
        assert len(times) == int(arm == "both")
        cost[t, arm] = sum(map(int, times))
        charges = re.findall(r"replay heap=(\d+) values=(\d+)", log)
        assert len(charges) == int(arm in (second, "bands"))
        for heap, values in charges:
            assert int(heap) <= extra and 0 < int(values) * 4 <= int(heap)
            print("usage", t, arm, heap, values)
        print(
            "reader",
            t,
            arm,
            cost[t, arm],
            re.search(r"(\d+)  maximum resident set size", log)[1],
        )
for passes in range(1, cycles + 1):
    for arm in arms:
        subset = [r for t, i, r in observed if i < passes * 8 and r["arm"] == arm]
        count = sum(r["state"] == "ok" for r in subset)
        ns = sum(int(r["ns"]) for r in subset)
        build = sum(cost[t, arm] for t in range(4))
        print(
            passes,
            arm,
            count,
            len(subset),
            round(ns / 1e9, 4),
            round(build / 1e9, 4),
            round(count * 1e9 / ns, 4),
            round(count * 1e9 / (ns + build), 4),
        )
for arm in arms:
    for i in range(cycles):
        trial = [r for t, j, r in observed if j // 8 == i and r["arm"] == arm]
        times = sorted(int(r["ns"]) for r in trial)
        hard = [
            round(int(r["ns"]) / 1e6, 3)
            if r["state"] == "ok"
            else f"timeout:{r['rows']}"
            for r in trial
            if r["key"] == next(iter(ref))
        ]
        print(
            "pass",
            i + 1,
            arm,
            hard,
            max(int(r["peak"]) for r in trial),
            [
                round(times[(q * len(times) + 99) // 100 - 1] / 1e6, 3)
                for q in [50, 95, 99]
            ],
        )
