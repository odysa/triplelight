"""Check every observation before computing per-process medians."""
import csv
import statistics
import sys
from pathlib import Path


def summarize(root, stride, mode):
    stem = root / f"{mode}-{stride}"
    with stem.with_suffix(".csv").open() as source:
        rows = list(csv.reader(source))
    if len(rows) != 9:
        raise ValueError(f"{stem}: expected nine observations")
    timings = []
    for i, row in enumerate(rows):
        layout, n, step, index, build, elapsed, peak, count = row
        if (layout, int(n), int(step), int(index), int(count)) != (mode, 100000, stride, i, 50000):
            raise ValueError(f"{stem}: unexpected observation {row}")
        if build != rows[0][4] or int(build) <= 0 or int(elapsed) <= 0 or int(peak) < 0:
            raise ValueError(f"{stem}: inconsistent metrics {row}")
        timings.append(int(elapsed))
    rss, = [int(line.split()[0]) for line in stem.with_suffix(".txt").read_text().splitlines()
            if "maximum resident set size" in line]
    print(stride, mode, round(int(build) / 1e6, 2),
          round(statistics.median(timings[1:]) / 1e3, 2), rows[0][6], round(rss / 2**20, 2))


if __name__ == "__main__":
    for interval in (0, 10000, 100, 2, 1):
        for variant in ("arena", "inline", "split"):
            summarize(Path(sys.argv[1]), interval, variant)
