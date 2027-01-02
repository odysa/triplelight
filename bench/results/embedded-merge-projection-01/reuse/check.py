from pathlib import Path
import re
import csv

if not __debug__:
    raise RuntimeError("assertions required")


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


ref = {
    r["key"]: r
    for r in read("../../embedded-directed-overlap-01/transfer/relaxed.tsv")
    if r["arm"] == "directed"
}
assert len(ref) == 8
arms = ["base", "short", "both"]
cost = {}
observed = []
for t in range(3):
    rows = read(f"run{t}.tsv")
    assert len(rows) == 72
    for j, r in enumerate(rows):
        i, p = divmod(j, 3)
        key = list(ref)[i % 8]
        assert (int(r["index"]), int(r["pos"]), r["arm"], r["key"]) == (
            i,
            p,
            arms[(i + p + t) % 3],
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
        assert re.findall(r"^request (.*)$", log, re.M) == list(ref) * 3
        times = re.findall(
            r"packed columns=2 heap=13242076 build_heap=13244552 ns=(\d+)", log
        )
        assert len(times) == int(arm == "both")
        cost[t, arm] = sum(map(int, times))
        print(
            "reader",
            t,
            arm,
            cost[t, arm],
            re.search(r"(\d+)  maximum resident set size", log)[1],
        )
for passes in range(1, 4):
    for arm in arms:
        subset = [r for t, i, r in observed if i < passes * 8 and r["arm"] == arm]
        count = sum(r["state"] == "ok" for r in subset)
        ns = sum(int(r["ns"]) for r in subset)
        build = sum(cost[t, arm] for t in range(3))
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
