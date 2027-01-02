from decimal import Decimal
import sys
import json
import zipfile

if not __debug__:
    raise RuntimeError("enable assertions")

from pathlib import Path
from collections import Counter
import hashlib
from statistics import median


def oracle(path):
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == "a3b575f388d2adfc0d49472fd810a582aebcec55972059616bd94e5653315650"
    )
    counts = {p: [0] * 9 for p in (950, 1452, 93)}
    n = Counter()
    blank = set()
    for line in path.read_text().splitlines():
        p, s, o, x = line.split()
        p = int(p)
        n[p] += 1
        if x == "?":
            blank.add(o)
            continue
        v = Decimal(x)
        for i, t in enumerate(
            [
                v < 0,
                0 <= v < 1,
                v == 1,
                1 < v <= 100,
                v > 100,
                5 < v < 5,
                -1 < v < 0,
                v >= 0,
                v < 1000000000,
            ]
        ):
            counts[p][i] += t
    assert n == {950: 542706, 1452: 51029, 93: 84390}
    assert (
        blank
        == {
            line.split()[0]
            for line in Path("names.txt").read_text().splitlines()
            if line.split()[1].startswith("_:")
        }
        and len(blank) == 12
    )
    return counts


def check(counts, read):
    for arm in ["general", "split", "rank"]:
        lat = {p: [] for p in counts}
        build = []
        mem = []
        for rep in [0] if arm == "general" else [1, 2, 3, 4]:
            key = f"{rep}-{arm}"
            log = read(key + ".log").splitlines()
            build.append(int(log[0].split()[1]) / 1e6)
            mem.append(
                int(next(line.split()[0] for line in log if "maximum resident" in line))
            )
            assert int(log[0].split()[3]) == (72144 if arm == "rank" else 0)
            seen = set()
            for row in read(key + ".csv").splitlines():
                mode, *cols = row.split(",")
                p, i, j, ns, answer = map(int, cols)
                assert arm == mode and answer == counts[p][i], (
                    key,
                    p,
                    i,
                    j,
                    answer,
                    counts[p][i],
                )
                assert (
                    (p, i, j) not in seen
                    and 0 <= j < (1 if mode == "general" else 9)
                    and 0 <= i < 9
                )
                seen.add((p, i, j))
                if j > 0 or mode == "general":
                    lat[p].append(ns / 1000)
            assert len(seen) == (27 if arm == "general" else 243)
        print(arm, median(build), median(mem), {p: median(v) for p, v in lat.items()})


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    counts = {
        int(k): v for k, v in json.loads((here / "counts.json").read_text()).items()
    }
    if "--source" in sys.argv:
        assert oracle(Path("samples.tsv")) == counts
    print(counts)
    if "--live" in sys.argv:
        check(counts, lambda name: Path(name).read_text())
    else:
        with zipfile.ZipFile(here / "raw.zip") as archive:
            check(counts, lambda name: archive.read(name).decode())
