from statistics import median
from pathlib import Path
import csv
import re
import sys


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def control(path, key):
    digests = {
        (r["rows"], r["sha256"], r["bag"])
        for r in read(path)
        if r["arm"] == "directed" and r["key"] == key and r["state"] == "ok"
    }
    assert len(digests) == 1
    return digests.pop()


base = Path(sys.argv[1])
keys = ["multiple_bgps/168", "transfer/570-27-6256-30"]
refs = [
    control(base / "run0.tsv", keys[0]),
    control(base / "transfer/relaxed.tsv", keys[1]),
]
for case in range(4):
    modes = ["bands", "cap"]
    data = read(f"run{case}.tsv")
    assert len(data) == 16
    order = keys[::-1] if case in (1, 2) else keys
    for j, r in enumerate(data):
        i, pos = divmod(j, 2)
        assert (int(r["index"]), int(r["pos"]), r["key"], r["arm"]) == (
            i,
            pos,
            order[i % 2],
            modes[(case + i + pos) % 2],
        )
        assert r["state"] == "ok" and r["spill"] == "0"
        assert (r["rows"], r["sha256"], r["bag"]) == refs[keys.index(r["key"])]
    for m in modes:
        log = Path(f"run{case}-{m}.err").read_text()
        assert re.findall(r"^request (.*)$", log, re.M) == order * 4
        charge = int(re.search(r"charge=(\d+)", log)[1])
        heap, values = map(
            int, re.search(r"replay heap=(\d+) values=(\d+)", log).groups()
        )
        assert heap == 16 << 20 and charge + heap <= 128 << 20
        admissions = re.findall(r"replay admit=(\d+) blocks=(\d+)", log)
        if m == "cap":
            assert all(int(b) * 3 <= 2 * (heap // 32) for p, b in admissions)
        print(case, m, values, admissions)
        for key in keys:
            times = [
                int(r["ns"]) / 1e6 for r in data if r["arm"] == m and r["key"] == key
            ]
            print(key, [round(t, 3) for t in times], round(median(times[1:]), 3))
