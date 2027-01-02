from pathlib import Path
from statistics import mean
import csv
import re
from hashlib import sha256

if not __debug__:
    raise RuntimeError("assertions required")
for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name
prev = Path("../embedded-directed-overlap-01/transfer")


def table(p):
    with Path(p).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


ref = {r["key"]: r for r in table(prev / "relaxed.tsv") if r["arm"] == "directed"}
counts = table(prev / "counts.tsv")
assert len(counts) == len(ref) == 8
for row in counts:
    assert ref[row["key"]]["rows"] == row["rows"]
    assert ref[row["key"]]["state"] == "ok"
for path in sorted(Path("logs").rglob("*.tsv")):
    data = table(path)
    assert len(data) == (2 if path.parent.name in ("packed", "merge") else 1)
    for r in data:
        assert r["state"] == "ok" and r["key"] in ref
        if path.parent.name in ("diag", "trace") and path.stem != "0":
            assert r["rows"] == "0"
        else:
            assert all(r[k] == ref[r["key"]][k] for k in ("rows", "sha256", "bag"))
for phase in range(4):
    trace = Path(f"logs/trace/{phase}.err").read_text()
    assert re.findall("packed hits=([0-9]+)", trace) == ["0", "0"]
    assert f"diag {phase} requests 1600454" in trace


def audit(root):
    arms = ["base", "short", "both"]
    records = {}
    for label in ["run0", "run1", "run2", "relaxed"]:
        rows = table(root / (label + ".tsv"))
        assert len(rows) == 24
        for j, r in enumerate(rows):
            i, p = divmod(j, 3)
            key = list(ref)[i]
            m = arms[(p + i + (0 if label == "relaxed" else int(label[-1]))) % 3]
            assert (int(r["index"]), int(r["pos"]), r["arm"], r["key"]) == (
                i,
                p,
                m,
                key,
            )
            assert r["state"] in ("ok", "timeout") and r["spill"] == "0"
            assert r["path"] == "star" and 0 <= int(r["peak"]) <= 16 << 20
            if r["state"] == "ok":
                for k in ("rows", "sha256", "bag"):
                    assert r[k] == ref[key][k], (key, k)
            else:
                assert label != "relaxed" and int(r["rows"]) <= int(ref[key]["rows"])
            records[label, m, key] = r
        for m in arms:
            log = (root / (label + "-" + m + ".err")).read_text()
            assert re.findall(r"^request (.*)$", log, re.M) == list(ref)
            assert "pair-stats heap=266240" in log
            assert ("packed columns=2 heap=13242076 build_heap=13244552" in log) == (
                m == "both"
            )
            print(
                label,
                m,
                re.search(r"(\d+)  maximum resident set size", log)[1],
                re.findall(r"build_heap=\d+ ns=(\d+)", log),
            )
    for m in arms:
        rows = [
            r for (label, a, k), r in records.items() if a == m and label != "relaxed"
        ]
        ok = sum(r["state"] == "ok" for r in rows)
        ns = sorted(int(r["ns"]) for r in rows)
        peaks = [int(r["peak"]) for r in rows]
        print(
            m,
            ok,
            round(ok * 1e9 / sum(ns), 4),
            round(mean(peaks), 1),
            max(peaks),
            [round(ns[(q * len(rows) + 99) // 100 - 1] / 1e6, 3) for q in [50, 95, 99]],
        )
    for key in ref:
        for a in arms:
            attempts = [records["run" + str(i), a, key] for i in range(3)]
            print(
                key,
                a,
                [
                    round(int(r["ns"]) / 1e6, 3) if r["state"] == "ok" else r["state"]
                    for r in attempts
                ],
                round(int(records["relaxed", a, key]["ns"]) / 1e6, 3),
            )


for folder in ("initial", "."):
    print(folder)
    audit(Path(folder))
