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
arms = ["owned", "borrow"]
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
print(
    "key first_owned first_borrow second_owned second_borrow (ms or negative partial groups)"
)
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
