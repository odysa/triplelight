"""Summarize checked timings, keeping failed comparisons in the denominator."""
import statistics
from pathlib import Path
import sys


def summarize(path):
    rows = [line.split() for line in path.read_text().splitlines()]
    if len(rows) != 48:
        raise ValueError(path)
    print(path.name, "fast", sum(r[3] == "true" for r in rows))
    for name in ("SUM", "AVG", "MIN", "MAX"):
        op = [r for r in rows if r[2] == name]
        if len(op) != 12:
            raise ValueError(op)
        print(name, *(round(statistics.median(float(r[i]) for r in op), 2)
                      for i in (4, 5, 6)),
              "slower", sum(float(r[4]) < float(r[6]) for r in op))


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        summarize(Path(arg))
