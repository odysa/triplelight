"""Summarize per-process medians of warm query latencies in the run.sh output."""
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median
import sys


def main(path):
    arms = ("baseline", "merge", "separate", "fused")
    medians = defaultdict(list)
    for file in sorted(path.glob("*-*.csv")):
        case, block = file.stem.rsplit("-", 1)
        values = defaultdict(lambda: defaultdict(list))
        with file.open() as stream:
            for row in csv.DictReader(stream):
                values[row["query"]][row["arm"]].append(int(row["us"]) / 1000)
        assert len(values) == (4 if case == "bi" else 1), file
        totals = [0.0] * len(arms)
        for name, by_arm in values.items():
            assert all(len(by_arm[arm]) == 4 for arm in arms), file
            times = [median(by_arm[arm]) for arm in arms]
            medians[case + "/" + name].append(times)
            totals = [a + b for a, b in zip(totals, times)]
        if case == "bi":
            medians["bi/sum"].append(totals)
    print("case blocks", *arms, "paired_median_speedup min max")
    for name, times in sorted(medians.items()):
        ratios = [row[0] / row[-1] for row in times]
        stats = [*map(median, zip(*times)), median(ratios), min(ratios), max(ratios)]
        print(name, len(times), *(f"{x:.2f}" for x in stats))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
