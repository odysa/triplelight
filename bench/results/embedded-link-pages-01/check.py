"""Check all arms and counters of the long posting cache study."""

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
keys = [r["key"] for r in table("../embedded-link-compact-01/run0.tsv")[::3]]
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
            assert int(r["peak"]) <= budget and int(r["spill"]) == 0
            assert len(bytes.fromhex(r["sha256"])) == 32 and len(bytes.fromhex(r["bag"])) == 16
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


for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name
assert Path("retain/binary.txt").read_bytes() == Path("final/binary.txt").read_bytes()
ref = table("cap/reference.tsv")
assert [r["key"] for r in ref] == ["multiple_bgps/138", "multiple_bgps/137"]
for r in ref:
    assert r["state"] == "ok"
    check(r)
    print("reference", r["key"], r["rows"], r["ns"], r["peak"])
audit = table("lexical/audit.tsv")
assert [r["key"] for r in audit] == [r["key"] for r in ref]
for r in audit:
    assert r["state"] == "ok"
    check(r)
assert Path("lexical/matching.log").read_text().splitlines() == [
    f"{r['key'].split('/')[-1]} equal {r['rows']}" for r in reversed(audit)
]
original = set(screen)
panel(Path("cap"), ["base", "four", "sixteen"], 16 << 20)
panel(Path("span"), ["base", "pages32", "pages512"], 16 << 20)
panel(Path("ways"), ["direct", "ways32", "ways128"], 16 << 20)
panel(Path("arena"), ["fixed", "pool8", "pool32"], 16 << 20)
panel(Path("retain"), ["fixed", "reuse8", "reuse32"], 16 << 20)
panel(Path("final"), ["base", "fixed", "reuse8"], 16 << 20)
assert set(screen) == original
