"""Deterministic synthetic inputs for the complete six-process design."""

import argparse
from pathlib import Path


def graph(case):
    # Predicates vary in fanout, skew and degree, with disjoint ordinary roles.
    width = 1 + case % 64
    branches = 1 + case // 64
    edges = {(x * x, (1 << 32) + (x * 13 + y * 73) % (2 * width + branches))
             for x in range(width) for y in range(branches)}
    if case % 13 == 0 and case < 364:
        center = 1 << 31
        edges.update(((0, center), (center, 1 << 32)))
        if case % 2:
            edges.add((center, 0))
    elif 1 <= case <= 4:
        edges.add((42_000, 42_000))
    return sorted(edges)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="ascii", newline="") as sink:
        sink.write("case\tsubject\tobject\n")
        for case in range(384):
            for s, t in graph(case):
                sink.write(f"{case}\t{s}\t{t}\n")


if __name__ == "__main__":
    main()
