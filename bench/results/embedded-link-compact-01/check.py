"""Check all arms and counters of the crossed bridge cache study."""

import csv
from pathlib import Path
from statistics import mean, median
from collections import Counter
from hashlib import sha256

if not __debug__:
    raise RuntimeError("run with assertions")


def table(name):
    with Path(name).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


expected = {r["key"]: int(r["rows"]) for r in table("../embedded-forest-01/answer.tsv")}
screen = {}


def check(r):
    k = r["key"]
    assert r["path"] == "star" and 0 <= int(r["rows"]) <= expected[k]
    assert 0 <= int(r["first_ns"]) <= int(r["ns"]) and 0 <= int(r["peak"]) <= 16 << 20
    if r["state"] == "ok":
        assert int(r["rows"]) == expected[k]
        answer = (r["sha256"], r["bag"])
        assert screen.setdefault(k, answer) == answer
    else:
        assert r["state"] == "timeout"


for path in [
    "../embedded-optional-leaf-01/integrated/integrated.tsv",
    "../embedded-driver-rows-01/panel.tsv",
]:
    for row in table(path):
        check(row)
original = set(screen)
keys = [r["key"] for r in table("run0.tsv")[::3]]
assert len(keys) == len(set(keys)) == 27
print("ordered keys", sha256("\n".join(keys).encode()).hexdigest())


def panel(folder, arms, budget):
    print(folder, arms)
    data = {}
    for t in range(3):
        rows = table(folder / f"run{t}.tsv")
        assert len(rows) == 81
        for j, r in enumerate(rows):
            i, p = divmod(j, 3)
            k = keys[i]
            m = arms[(i + p + t) % 3]
            assert (r["index"], r["pos"], r["arm"], r["key"]) == (str(i), str(p), m, k)
            check(r)
            assert int(r["peak"]) <= budget
            data[t, m, k] = r
        for m in arms:
            log = (folder / f"run{t}-{m}.err").read_text().splitlines()
            assert [
                line.split()[1] for line in log if line.startswith("request ")
            ] == keys
            [rss] = [
                int(line.split()[0])
                for line in log
                if "maximum resident set size" in line
            ]
            print("rss", t, m, rss)
    print("new successes", sorted(set(screen) - original))
    for m in arms:
        for trials in [[0], [1], [2], range(3)]:
            results = [data[t, m, k] for t in trials for k in keys]
            times = sorted(int(r["ns"]) for r in results)
            ok = sum(r["state"] == "ok" for r in results)
            sec = sum(times) / 1e9
            peaks = [int(r["peak"]) for r in results]
            print(
                m,
                len(results),
                ok,
                len(results) - ok,
                round(sec, 4),
                round(ok / sec, 5),
                round(mean(peaks), 2),
                max(peaks),
                max(int(r["spill"]) for r in results),
                *[
                    round(times[(q * len(times) + 99) // 100 - 1] / 1e6, 4)
                    for q in [50, 95, 99]
                ],
            )
    for m in arms[1:]:
        paired = Counter()
        saved = Counter()
        elapsed = []
        delivered = []
        for t in range(3):
            for k in keys:
                a = data[t, arms[0], k]
                b = data[t, m, k]
                paired[a["state"], b["state"]] += 1
                saved[int(a["peak"]) - int(b["peak"])] += 1
                if a["state"] != b["state"]:
                    print(t, m, k, a["state"], b["state"])
                elif a["state"] == "ok":
                    elapsed.append(int(b["ns"]) / int(a["ns"]))
                elif int(a["rows"]):
                    delivered.append(int(b["rows"]) / int(a["rows"]))
        print(
            m,
            sorted(paired.items()),
            sorted(saved.items()),
            round(median(elapsed), 5),
            round(median(delivered), 5),
        )
    print(
        "rows per timeout as negative values, completed ms, in arm order for each pass"
    )
    for k in keys:
        print(
            k,
            *[
                round(int(r["ns"]) / 1e6, 4) if r["state"] == "ok" else -int(r["rows"])
                for t in range(3)
                for m in arms
                for r in [data[t, m, k]]
            ],
        )


panel(Path("."), ["split", "compact", "double"], 16 << 20)
panel(Path("tight"), ["original", "small", "packed"], 256 << 10)
panel(Path("fit"), ["original", "small", "adaptive"], 256 << 10)


# Exploratory stratum defined by the observed regular-panel peak delta.
# Keep the full panel primary and report potential admission effects separately.
regular = table("run0.tsv")
peaks = {(r["key"], r["arm"]): int(r["peak"]) for r in regular}
eligible = {k for k in keys if peaks[k, "split"] - peaks[k, "compact"] == 49152}
assert len(eligible) == 19
print("exploratory peak-delta keys", sorted(eligible))
for folder in (Path("."), Path("tight"), Path("fit")):
    rows = [r for t in range(3) for r in table(folder / f"run{t}.tsv")]
    for m in sorted({r["arm"] for r in rows}):
        cohort = [r for r in rows if r["arm"] == m and r["key"] in eligible]
        print(
            folder,
            m,
            len(cohort),
            sum(r["state"] == "ok" for r in cohort),
            round(sum(int(r["ns"]) for r in cohort) / 1e9, 5),
        )
