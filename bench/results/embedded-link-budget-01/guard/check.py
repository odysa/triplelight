"""Check three guarded joins, preserving both direction-specific orders."""

import csv
from pathlib import Path
from statistics import median

if not __debug__:
    raise RuntimeError("assertions required")


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


keys = [f"multiple_bgps/{q}" for q in (168, 167, 212)]
arms = ["normal", "reverse", "guard", "guardpool"]
card = {r["key"]: int(r["rows"]) for r in table("../embedded-forest-01/answer.tsv")}
bags, ordered = {}, {}
observations = {}


def answer(row, direction):
    k = row["key"]
    assert int(row["rows"]) == card[k]
    assert bags.setdefault(k, row["bag"]) == row["bag"]
    assert ordered.setdefault((k, direction), row["sha256"]) == row["sha256"]


for i in range(5):
    for r in table(f"demand/run{i}.tsv"):
        if r["key"] in keys and r["state"] == "ok":
            answer(r, "normal")

for label, t in [("relaxed", 0)] + [(f"run{j}", j) for j in range(4)]:
    rows = table(f"guard/{label}.tsv")
    assert len(rows) == len(keys) * len(arms)
    for a in arms:
        log = Path(f"guard/{label}-{a}.err").read_text().splitlines()
        assert log[0].split()[1:3] == [
            "sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557",
            "edges=1253567798",
        ]
        assert [s.split()[1] for s in log if s.startswith("request ")] == keys
        [rss] = [int(s.split()[0]) for s in log if "maximum resident set size" in s]
        print("rss", label, a, rss)
    for j, r in enumerate(rows):
        i, p = divmod(j, len(arms))
        k, a = keys[i], arms[(i + p + t) % len(arms)]
        assert (r["index"], r["pos"], r["arm"], r["key"]) == (str(i), str(p), a, k)
        assert r["path"] == "star" and int(r["spill"]) == 0
        assert 0 <= int(r["peak"]) <= 16 << 20
        assert 0 <= int(r["first_ns"]) <= int(r["ns"])
        assert (
            len(bytes.fromhex(r["sha256"])) == 32 and len(bytes.fromhex(r["bag"])) == 16
        )
        if r["state"] == "ok":
            answer(r, "normal" if a == "normal" else "reverse")
        else:
            assert r["state"] == "timeout" and 0 <= int(r["rows"]) <= card[k]
        if label == "relaxed":
            print(label, k, a, r["state"], r["rows"], r["ns"], r["peak"])
        else:
            observations[k, a, t] = r

for k in keys:
    assert (k, "normal") in ordered and (k, "reverse") in ordered
    for a in arms:
        subset = [observations[k, a, t] for t in range(4)]
        print(
            k,
            a,
            sum(r["state"] == "ok" for r in subset),
            median(int(r["rows"]) for r in subset),
            round(median(int(r["ns"]) for r in subset) / 1e6, 3),
            max(int(r["peak"]) for r in subset),
        )
