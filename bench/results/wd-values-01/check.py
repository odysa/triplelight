"""Independent exact-decimal counts on the pinned raw lexical projection."""
from collections import defaultdict
import csv
from decimal import Decimal
import hashlib
from pathlib import Path
import statistics
import sys

bounds = {200: (10, 15), 1128: (-15, 5), 5130: (125, 275),
          948: (121, 584), 90: (0, 1), 1138: (-1, 0)}
modes = ["arena", "residual", "inline", "split"]


def need(ok):
    if not ok:
        raise ValueError("unexpected artifact")


def oracle(path):
    need(hashlib.sha256(path.read_bytes()).hexdigest() ==
         "9a017ac7f45d605289ed8e3ed894e7cb3a2d6a9fd01712e2ed7ac9546ce634dd")
    values = defaultdict(list)
    with path.open() as f:
        for line in f:
            p, subject, obj, text = line.split()
            values[int(p)].append(Decimal(text))
    answers = {}
    for p, (lo, hi) in bounds.items():
        v = values[p]
        need(len(v) == 100000)
        answers[p] = [sum(lo <= x < hi for x in v), sum(lo < x < hi for x in v),
                      v.count(lo), sum(hi < x < lo for x in v)]
    return answers


def report(answers, root):
    for mode in modes:
        data = defaultdict(list)
        coverage = {}
        builds = set()
        with (root / (mode + ".csv")).open() as f:
            for layout, *fields in csv.reader(f):
                p, inline, case, i, build, elapsed, count = map(int, fields)
                need(mode == layout and 0 <= case < 4 and count == answers[p][case])
                need(0 <= inline <= 100000 and coverage.setdefault(p, inline) == inline)
                need(elapsed > 0 and build > 0 and i == len(data[p, case]))
                data[p, case].append(elapsed)
                builds.add(build)
        need(len(builds) == 1)
        rss, = [int(x.split()[0]) for x in (root / (mode + ".txt")).read_text().splitlines()
                if "maximum resident set size" in x]
        print(mode, "build_ms", builds.pop()/1000, "peak_MiB", round(rss/2**20, 2))
        for p in bounds:
            times = [data[p, i] for i in range(4)]
            need(all(len(t) == 5 for t in times))
            print(p, coverage[p], *(round(statistics.median(t[1:])/1000, 2) for t in times))


if __name__ == "__main__":
    expected = oracle(Path(sys.argv[1]))
    print(expected)
    for arg in sys.argv[2:]:
        report(expected, Path(arg))
