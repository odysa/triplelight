"""Check the crossed grouped-ID experiment against independent counts."""

import csv
from collections import Counter
from pathlib import Path
from statistics import median
import re

if not __debug__:
    raise RuntimeError("checks require assertions")


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


reference = Path("../embedded-forest-01")
expected = {r["key"]: r for r in table(reference / "answer.tsv")}
prior = table(reference / "groups.tsv")
known = {r["key"]: r["answer"] for r in prior if r["state"] == "ok"}
keys = [r["key"] for r in prior]
assert len(keys) == len(set(keys)) == 57
arms = ["off", "word"]
runs = {}
for t, label in enumerate(["first", "second"]):
    panel = table(label + ".tsv")
    assert len(panel) == 114
    print(label)
    data = {}
    for j, r in enumerate(panel):
        i, pos = divmod(j, 2)
        k = keys[i]
        arm = arms[(i + pos + t) % 2]
        assert (r["index"], r["pos"], r["arm"], r["mode"], r["key"]) == (
            str(i),
            str(pos),
            arm,
            "ids",
            k,
        )
        data[arm, k] = r
    runs[label] = data
    for arm in arms:
        log = Path(f"{label}-{arm}.err").read_text().splitlines()
        assert "edges=1253567798" in log[0]
        [rss] = [
            int(line.split()[0]) for line in log if "maximum resident set size" in line
        ]
        times = []
        count = 0
        peak = spill = 0
        for k in keys:
            r = data[arm, k]
            [line] = [line for line in log if line.startswith("decode " + k + " ")]
            n = int(line.split()[2])
            r["emitted"] = n
            assert 0 <= n <= int(expected[k]["centers"])
            times.append(int(r["ns"]))
            peak = max(peak, int(r["peak"]))
            spill = max(spill, int(r["spill"]))
            if r["state"] == "ok":
                groups, total, digest = r["answer"].split(":")
                assert int(groups) == n == int(expected[k]["centers"])
                assert total == expected[k]["rows"] and re.fullmatch(
                    "[a-f0-9]{64}", digest
                )
                assert known.setdefault(k, r["answer"]) == r["answer"]
                count += 1
            else:
                assert r["state"] == "error" and r["answer"] == "-"
                assert f"{k} query timed out partial={n}" in log
        print(
            arm,
            count,
            57 - count,
            round(sum(times) / 1e9, 4),
            round(count * 1e9 / sum(times), 5),
            peak,
            spill,
            rss,
        )
    pairs = Counter()
    ratios = {"ok": [], "error": []}
    for k in keys:
        a, b = [data[m, k] for m in arms]
        pairs[a["state"], b["state"]] += 1
        if a["state"] != b["state"]:
            print(k, a["state"], b["state"])
        else:
            field = "ns" if a["state"] == "ok" else "emitted"
            ratios[a["state"]].append(int(b[field]) / int(a[field]))
    print(sorted(pairs.items()))
    for state, values in ratios.items():
        print(
            state,
            len(values),
            round(median(values), 5),
            round(min(values), 5),
            round(max(values), 5),
        )
print("distinct successful queries", len(known))
print("key first_off first_word second_off second_word (ms or negative partial groups)")
for k in keys:
    print(
        k,
        *[
            round(int(r["ns"]) / 1e6, 4) if r["state"] == "ok" else -r["emitted"]
            for run in runs.values()
            for arm in arms
            for r in [run[arm, k]]
        ],
    )


def audit_groups(path, mode):
    for r in table(path):
        k = r["key"]
        assert r["state"] == "ok" and mode == r["mode"]
        groups, total, digest = r["answer"].split(":")
        assert groups == expected[k]["centers"] and total == expected[k]["rows"]
        assert len(bytes.fromhex(digest)) == 32
        assert known.setdefault(k, r["answer"]) == r["answer"]


audit_groups("lexical/audit.tsv", "audit")
assert {r["key"] for r in table("lexical/audit.tsv")} == {
    f"multiple_bgps/{i}" for i in (512, 513, 595, 596)
}
checks = (Path("lexical") / "bags.sha256").read_text().splitlines()
assert len(checks) == 8
for a, b in zip(checks[::2], checks[1::2]):
    digest, file = a.split()
    assert len(bytes.fromhex(digest)) == 32
    assert b.split() == [digest, file.replace(".ref.", ".tsv.")]
print("lexical", *[line.split()[1] for line in checks[::2]])

base = table("../embedded-optional-leaf-01/integrated/integrated.tsv")
ordered = [r["key"] for r in base if r["mode"] == "grow"]
assert ordered == list(expected)
digests = {}


def binding(r):
    k = r["key"]
    n = int(expected[k]["rows"])
    assert r["path"] == "star" and 0 <= int(r["peak"]) <= 16 << 20
    assert 0 <= int(r["rows"]) <= n and int(r["first_ns"]) <= int(r["ns"])
    if r["state"] == "ok":
        assert int(r["rows"]) == n
        result = (r["sha256"], r["bag"])
        assert digests.setdefault(k, result) == result
    else:
        assert r["state"] == "timeout"


for r in base:
    binding(r)
panel = table("panel.tsv")
assert len(panel) == 480
data = {}
for j, r in enumerate(panel):
    i, pos = divmod(j, 2)
    m = arms[(i + pos) % 2]
    k = ordered[i]
    assert (r["index"], r["pos"], r["key"], r["mode"]) == (str(i), str(pos), k, m)
    binding(r)
    data[m, k] = r
print("bindings")
for m in arms:
    log = Path(f"panel-{m}.err").read_text().splitlines()
    [rss] = [
        int(line.split()[0]) for line in log if "maximum resident set size" in line
    ]
    rows = [data[m, k] for k in ordered]
    ok = sum(r["state"] == "ok" for r in rows)
    seconds = sum(int(r["ns"]) for r in rows) / 1e9
    print(
        m,
        ok,
        len(rows) - ok,
        round(seconds, 4),
        round(ok / seconds, 5),
        max(int(r["peak"]) for r in rows),
        max(int(r["spill"]) for r in rows),
        rss,
    )
pairs = Counter()
for k in ordered:
    a, b = [data[m, k] for m in arms]
    pairs[a["state"], b["state"]] += 1
    if a["state"] != b["state"]:
        print(k, a["state"], b["state"])
print(sorted(pairs.items()))


def latency(rows):
    elapsed = sorted(int(r["ns"]) for r in rows)
    return tuple(
        round(elapsed[(len(elapsed) * q + 99) // 100 - 1] / 1e6, 4)
        for q in (50, 95, 99)
    )


print("p50 p95 p99 in ms, observed all then successes only")
for name, column in [("first", "arm"), ("second", "arm"), ("panel", "mode")]:
    rows = table(name + ".tsv")
    for m in arms:
        arm_rows = [r for r in rows if r[column] == m]
        print(
            name,
            m,
            latency(arm_rows),
            latency([r for r in arm_rows if r["state"] == "ok"]),
        )

print("binding paired median time ratio for successes, delivered ratio for timeouts")
for state, field in [("ok", "ns"), ("timeout", "rows")]:
    common = [k for k in ordered if all(data[m, k]["state"] == state for m in arms)]
    ratios = [
        int(data["word", k][field]) / int(data["off", k][field])
        for k in common
        if int(data["off", k][field])
    ]
    print(state, len(common), len(ratios), round(median(ratios), 5))
for label in ["trace", "word"]:
    pilot = table(f"pilot/{label}.tsv")
    assert [r["key"].split("/")[-1] for r in pilot] == [
        "150",
        "512",
        "596",
        "513",
        "155",
        "434",
    ]
    for r in pilot:
        if r["state"] == "ok":
            assert r["answer"] == known[r["key"]]
        else:
            assert r["state"] == "error" and r["answer"] == "-"
    print("pilot", label, Counter(r["state"] for r in pilot).most_common())

repeats = table("boundary/repeat.tsv")
assert len(repeats) == 12
for i, row in enumerate(repeats):
    assert row["key"] == "multiple_bgps/126" and row["state"] == "ok"
    assert row["mode"] == arms[(i // 2 + i % 2) % 2]
    binding(row)
for mode in arms:
    ns = [int(r["ns"]) for r in repeats if r["mode"] == mode]
    s = Path(f"boundary/repeat-{mode}.err").read_text()
    assert s.count("request multiple_bgps/126\n") == 6 and "driver rows " not in s
    print("boundary", mode, round(median(ns) / 1e6, 4), sum(n > 2e9 for n in ns))
