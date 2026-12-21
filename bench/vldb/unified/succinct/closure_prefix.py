"""Counterfactual byte cost of every frequency prefix on the same role alphabets."""

import argparse
from collections import Counter
import csv
from pathlib import Path

from band_score import ceiling, words
from closure_check import layout
from evidence import DUMPS, RESULTS, require
from fork_check import source_pairs
from fork_join_panel import images
from joint_check import width
from object_score import source
from ternary_panel import price

FIELDS = ("fixture", "toll", "chosen_k", "chosen_bytes", "same_k_bytes", "prefix_k",
          "prefix_bytes", "base_bytes", "guard_bytes", "prefix_guard_bytes", "prefixes")


def schedule(pairs, alphabet):
    d = width(alphabet)
    low = (1 << d) - 1
    counts = Counter(x & low for x in pairs)
    priority = sorted(counts, key=lambda i: (-counts[i], i))
    rank = {code: i for i, code in enumerate(priority, 1)}
    require(len(rank) == alphabet, "alphabet coverage")
    # For every cell at every depth, count its last frequency rank.
    # At that k the cell disappears. Track right children independently.
    active = [0] * (d+1)
    rights = [0] * d
    release = [[0] * (d+1) for _ in range(alphabet+1)]
    sides = [[0] * d for _ in range(alphabet+1)]
    for depth in range(d+1):
        prior = latest = 0
        for x in pairs:
            key = x >> (d-depth)
            if key != prior and latest:
                active[depth] += 1
                release[latest][depth] += 1
                if depth and prior & 1:
                    rights[depth-1] += 1
                    sides[latest][depth-1] += 1
                latest = 0
            latest = max(latest, rank[x & low])
            prior = key
        active[depth] += 1
        release[latest][depth] += 1
        if depth and prior & 1:
            rights[depth-1] += 1
            sides[latest][depth-1] += 1

    m = active[0]
    result = [min(price(active, rights)[0])]
    cost = 16
    for i, code in enumerate(priority, 1):
        active = [n-e for n, e in zip(active, release[i], strict=True)]
        rights = [n-e for n, e in zip(rights, sides[i], strict=True)]
        cost += 8 + 8 * layout(m, counts[code])[0]
        live = active[0]
        directory = 0 if live in (m, 0) else min(8*words(m), 8+8*ceiling(m-live, 2))
        prices, _ = price(active, rights)
        suffix = min(prices[0], min(prices[1:])-8)
        result.append(cost + directory + suffix)
    require(not any(active) and not any(rights), "all prefixes expired")
    return result


def record(data, costs, output):
    with costs.open() as stream:
        arms = {(r["fixture"], r["mode"]): r for r in csv.DictReader(stream)}
    with output.open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for graph in DUMPS:
            baseline = images()[graph, "off"]
            o, n = int(baseline["objects"]), int(baseline["n"])
            header = int(baseline["image"]) - 8*(1+width(o))*words(n)
            pairs = source_pairs(Path(source(graph, data)[0][1:]))
            sizes = [header + t for t in schedule(pairs, o)]
            require(sizes[0] == int(arms[graph, "ternary-price"]["image"]), graph)
            for toll in (0, 64, 512):
                arm = arms[graph, f"detach-{toll}"]
                k = int(arm["selected"])
                b = int(arm["image"])
                best = min(range(1, len(sizes)), key=lambda i: (sizes[i] + toll*i, i))
                guard = b if b + toll*k < sizes[0] else sizes[0]
                alternative = sizes[best] if sizes[best] + toll*best < sizes[0] else sizes[0]
                writer.writerow([graph, toll, k, b, sizes[k], best, sizes[best], sizes[0],
                                 guard, alternative, len(sizes)])


def audit(path, costs):
    with costs.open() as stream:
        arms = {(r["fixture"], r["mode"]): r for r in csv.DictReader(stream)}
    with path.open() as stream:
        rows = csv.DictReader(stream)
        require(tuple(rows.fieldnames) == FIELDS, path)
        for graph in DUMPS:
            for toll in (0, 64, 512):
                row = next(rows)
                arm = arms[graph, f"detach-{toll}"]
                require(row["fixture"] == graph and int(row["toll"]) == toll, row)
                require(row["chosen_k"] == arm["selected"] and row["chosen_bytes"] == arm["image"], row)
                require(int(row["prefixes"]) == int(arm["objects"]) + 1, row)
                policy = f"closure-{toll}" if toll else "closure"
                require(row["guard_bytes"] == arms[graph, policy]["image"], row)
                require(row["base_bytes"] == arms[graph, "ternary-price"]["image"], row)
                if int(row["chosen_k"]) > 0:
                    require(int(row["prefix_bytes"]) + toll*int(row["prefix_k"])
                            <= int(row["same_k_bytes"]) + toll*int(row["chosen_k"]), row)
                print(graph, toll, row["chosen_bytes"], row["same_k_bytes"], row["prefix_bytes"])
        require(next(rows, None) is None, "extra comparisons")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--costs", type=Path, default=RESULTS / "closure-a49" / "costs.csv")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.data or args.output:
        if not (args.data and args.output):
            parser.error("replay requires data and output")
        record(args.data, args.costs, args.output)
    audit(args.output or RESULTS / "closure-a49" / "frequency.csv", args.costs)
