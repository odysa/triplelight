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
modes = ["short", "small", "bands", "both"]
data = read("run0.tsv")
assert len(data) == 32
for j, r in enumerate(data):
    i, pos = divmod(j, 4)
    assert (int(r["index"]), int(r["pos"]), r["key"], r["arm"]) == (
        i,
        pos,
        keys[i % 2],
        modes[(i + pos) % 4],
    )
    assert r["state"] == "ok" and r["spill"] == "0"
    assert (r["rows"], r["sha256"], r["bag"]) == refs[i % 2]
for m in modes:
    log = Path("run0-" + m + ".err").read_text()
    assert re.findall(r"^request (.*)$", log, re.M) == keys * 4
    heap = int(re.search(r"charge=(\d+)", log)[1])
    for extra in re.findall(r"(?:replay heap|build_heap)=(\d+)", log):
        heap += int(extra)
    assert heap <= 128 << 20
    print(m, heap, re.findall(r"replay admit=(\d+)", log))
    for key in keys:
        print(
            key,
            [
                round(int(r["ns"]) / 1e6, 3)
                for r in data
                if r["arm"] == m and r["key"] == key
            ],
        )
