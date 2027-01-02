"""Audit rotation, cardinalities, costs and answer identities for every attempt."""

import csv
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from statistics import mean, median

if not __debug__:
    raise RuntimeError("assertions required")


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name

grid = [
    f"grid/{a}-{b}-{t}-{r}"
    for a, b, t, r in product((1082, 625), (17, 131), (6256, 35657), (36, 150))
]
control = "multiple_bgps/168"
keys = grid + [control]
refs = table("counts.tsv")
assert [r["key"] for r in refs] == keys
expected = {r["key"]: int(r["rows"]) for r in refs}
assert expected[control] == 16893224
extra = [
    f"new/{a}-{b}-{t}-37" for a, b, t in product((569, 577), (27, 495), (6256, 35657))
]
more = table("parity/counts.tsv")
assert [r["key"] for r in more] == extra
expected.update({r["key"]: int(r["rows"]) for r in more})
largest = "grid/625-17-6256-150"
bags, orders = {}, {}
for row in table("../embedded-link-budget-01/guard/relaxed.tsv"):
    if row["key"] == control:
        direction = "normal" if row["arm"] == "normal" else "repeat"
        assert row["state"] == "ok" and int(row["rows"]) == expected[control]
        assert bags.setdefault(control, row["bag"]) == row["bag"]
        assert orders.setdefault((control, direction), row["sha256"]) == row["sha256"]


overlap = {(int(r["a"]), int(r["b"])): r for r in table("overlap.tsv")}
assert len(overlap) == 8
reverse_count = {}
for r in refs + more:
    k = r["key"]
    pair = (
        (1082, 17) if k == control else tuple(map(int, k.split("/")[1].split("-")[:2]))
    )
    meta = overlap[pair]
    reverse_count[k] = int(meta["reverse_probes"])
    assert 0 <= int(meta["distinct_keys"]) <= reverse_count[k] <= int(r["bridge_edges"])
    assert 0 <= int(r["probes"]) <= int(r["bridge_edges"])


def audit(folder, policy, divisor, timed, relax):
    print(policy)
    data = {}
    choice = {}
    for r in refs + more:
        k = r["key"]
        assert 2 <= int(r["guard_keys"]) <= 512
        threshold = min(int(r["left_edges"]), int(r["bridge_edges"])) // divisor
        choice[k] = "repeat" if int(r["probes"]) > threshold else "normal"

    arms = ["normal", "repeat", policy]
    for label, t in [("relaxed", 0)] + [(f"run{i}", i) for i in range(3)]:
        keys = relax if label == "relaxed" else timed
        rows = table(folder / f"{label}.tsv")
        assert len(rows) == len(arms) * len(keys)
        for j, row in enumerate(rows):
            i, pos = divmod(j, len(arms))
            k = keys[i]
            arm = arms[(i + pos + t) % 3]
            assert (row["key"], row["arm"], int(row["index"]), int(row["pos"])) == (
                k,
                arm,
                i,
                pos,
            )
            assert row["path"] == "star" and int(row["spill"]) == 0
            assert 0 <= int(row["peak"]) <= 16 << 20
            assert 0 <= int(row["first_ns"]) <= int(row["ns"])
            assert 0 <= int(row["rows"]) <= expected[k]
            assert (
                len(bytes.fromhex(row["sha256"])) == 32
                and len(bytes.fromhex(row["bag"])) == 16
            )
            if row["state"] == "ok":
                assert int(row["rows"]) == expected[k]
                assert bags.setdefault(k, row["bag"]) == row["bag"], (k, arm, label)
                direction = choice[k] if arm == policy else arm
                assert (
                    orders.setdefault((k, direction), row["sha256"]) == row["sha256"]
                ), (
                    k,
                    arm,
                    label,
                    direction,
                )
            else:
                assert row["state"] == "timeout"
            data[label, k, arm] = row
        for arm in arms:
            log = (folder / f"{label}-{arm}.err").read_text().splitlines()
            assert log[0].split()[1:3] == [
                "sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557",
                "edges=1253567798",
            ]
            assert [s.split()[1] for s in log if s.startswith("request ")] == keys
            [rss] = [int(s.split()[0]) for s in log if "maximum resident set size" in s]
            print("rss", label, arm, rss)

    def summarize(subset):
        for arm in arms:
            attempts = [data[f"run{i}", k, arm] for k in subset for i in range(3)]
            times = sorted(int(r["ns"]) for r in attempts)
            peaks = [int(r["peak"]) for r in attempts]
            ok = sum(r["state"] == "ok" for r in attempts)
            print(
                arm,
                len(attempts),
                ok,
                len(attempts) - ok,
                round(ok * 1e9 / sum(times), 5),
                round(mean(peaks), 2),
                max(peaks),
                *[
                    round(times[(q * len(times) + 99) // 100 - 1] / 1e6, 3)
                    for q in [50, 95, 99]
                ],
            )
        for fixed in arms[:2]:
            pairs = Counter()
            ratios = []
            for i in range(3):
                for k in subset:
                    a, b = (data[f"run{i}", k, m] for m in (fixed, policy))
                    pairs[a["state"], b["state"]] += 1
                    if a["state"] == b["state"] == "ok":
                        ratios.append(int(b["ns"]) / int(a["ns"]))
            print(
                fixed,
                sorted(pairs.items()),
                round(median(ratios), 4) if ratios else None,
            )

    assert all(k in bags for k in timed)
    for k in relax:
        if k == largest:
            assert data["relaxed", k, "normal"]["state"] == "timeout"
    print("grid")
    summarize(grid)
    if policy == "parity":
        print("new")
        summarize(extra)
    if policy == "parity":
        for subset in (grid, extra):
            # Diagnostic count only. No execution or metadata costs
            # are paid by this retrospective selection.
            successes = 0
            for k in subset:
                arm = (
                    "repeat"
                    if int(next(r for r in refs + more if r["key"] == k)["probes"])
                    > reverse_count[k]
                    else "normal"
                )
                successes += sum(
                    data[f"run{i}", k, arm]["state"] == "ok" for i in range(3)
                )
            print("retrospective selection", successes, len(subset) * 3)
    print("control")
    summarize([control])
    print(
        "relaxed successes",
        sum(data["relaxed", k, a]["state"] == "ok" for k in relax for a in arms),
    )
    for k in timed:
        relaxed = [data["relaxed", k, a] for a in arms] if k in relax else []
        print(
            k,
            choice[k],
            *[
                round(int(r["ns"]) / 1e6, 3) if r["state"] == "ok" else "timeout"
                for r in relaxed
            ],
            *[
                sum(data[f"run{i}", k, a]["state"] == "ok" for i in range(3))
                for a in arms
            ],
        )


[verification] = table("verify.tsv")
assert verification["key"] == largest
assert verification["state"] == "ok" and verification["path"] == "star"
assert int(verification["rows"]) == expected[largest] == 193478240
bags[largest] = verification["bag"]
orders[largest, "normal"] = verification["sha256"]
audit(Path("."), "volume", 16, keys, keys)
audit(Path("parity"), "parity", 1, keys + extra, extra)
assert len(bags) == len(expected) and len(orders) == 2 * len(expected)
print("checked cardinalities", len(bags), "directional digests", len(orders))
