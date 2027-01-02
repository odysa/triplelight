"""Check all arms and counters of the posting budget study."""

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


def check(r, flipped=False):
    k = r["key"]
    assert r["path"] == "star" and 0 <= int(r["rows"]) <= expected[k]
    assert 0 <= int(r["first_ns"]) <= int(r["ns"]) and 0 <= int(r["peak"]) <= 16 << 20
    if r["state"] == "ok":
        assert int(r["rows"]) == expected[k]
        answer = (r["sha256"], r["bag"])
        if flipped:
            assert screen[k][1] == answer[1]
            assert answer == reverse168
        else:
            assert screen.setdefault(k, answer) == answer
    else:
        assert r["state"] == "timeout"


for path in [
    "../embedded-optional-leaf-01/integrated/integrated.tsv",
    "../embedded-driver-rows-01/panel.tsv",
]:
    for row in table(path):
        check(row)
keys = [r["key"] for r in table("../embedded-link-compact-01/run0.tsv")[::3]]
assert len(keys) == len(set(keys)) == 27
print("ordered keys", sha256("\n".join(keys).encode()).hexdigest())


def panel(folder, arms, budget):
    print(folder, arms)
    data = {}
    n = len(arms)
    for t in range(n):
        rows = table(folder / f"run{t}.tsv")
        assert len(rows) == n * len(keys)
        for j, r in enumerate(rows):
            i, p = divmod(j, n)
            k = keys[i]
            m = arms[(i + p + t) % n]
            assert (r["index"], r["pos"], r["arm"], r["key"]) == (str(i), str(p), m, k)
            check(r, m == "route" and k == "multiple_bgps/168")
            assert int(r["peak"]) <= budget and int(r["spill"]) == 0
            assert (
                len(bytes.fromhex(r["sha256"])) == 32
                and len(bytes.fromhex(r["bag"])) == 16
            )
            data[t, m, k] = r
        for m in arms:
            log = (folder / f"run{t}-{m}.err").read_text().splitlines()
            assert [
                line.split()[1] for line in log if line.startswith("request ")
            ] == keys
            assert log[0].split()[:3] == [
                "degree-open",
                "sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557",
                "edges=1253567798",
            ]
            [rss] = [
                int(line.split()[0])
                for line in log
                if "maximum resident set size" in line
            ]
            print("rss", t, m, rss)
    print("new successes", sorted(set(screen) - original))
    for m in arms:
        for trials in [[t] for t in range(n)] + [range(n)]:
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
    comparisons = [(arms[0], m) for m in arms[1:]]
    comparisons.extend(zip(arms[1:], arms[2:]))
    for control, m in comparisons:
        paired = Counter()
        saved = Counter()
        elapsed = []
        delivered = []
        for t in range(n):
            for k in keys:
                a = data[t, control, k]
                b = data[t, m, k]
                paired[a["state"], b["state"]] += 1
                saved[int(a["peak"]) - int(b["peak"])] += 1
                if a["state"] != b["state"]:
                    print(t, control, m, k, a["state"], b["state"])
                elif a["state"] == "ok":
                    elapsed.append(int(b["ns"]) / int(a["ns"]))
                elif int(a["rows"]):
                    delivered.append(int(b["rows"]) / int(a["rows"]))
        print(
            m,
            control,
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
                for t in range(n)
                for m in arms
                for r in [data[t, m, k]]
            ],
        )


for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name
previous = Path("../embedded-link-pages-01")
assert (
    Path("share/binary.txt").read_bytes()
    == (previous / "final/binary.txt").read_bytes()
)
for r in table(previous / "lexical/audit.tsv"):
    check(r)
original = set(screen)
panel(Path("share"), ["base", "small", "reuse8"], 16 << 20)
panel(Path("demand"), ["base", "short", "wide", "narrow", "demand"], 16 << 20)
assert set(screen) == original
for row in table("guard/relaxed.tsv"):
    assert row["state"] == "ok"
    if row["arm"] == "normal":
        check(row)
    if row["key"] == "multiple_bgps/168" and row["arm"] == "guardpool":
        reverse168 = (row["sha256"], row["bag"])
assert screen["multiple_bgps/168"][1] == reverse168[1]
assert screen["multiple_bgps/168"][0] != reverse168[0]
original = set(screen)
panel(Path("route"), ["base", "demand", "route"], 16 << 20)
assert set(screen) == original
[audit] = table("lexical/audit.tsv")
assert audit["key"] == "multiple_bgps/168" and audit["state"] == "ok"
check(audit, flipped=True)
assert Path("lexical/matching.log").read_text().strip() == f"168 equal {audit['rows']}"
