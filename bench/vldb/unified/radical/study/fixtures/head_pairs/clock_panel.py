"""Extract paid schedule diagnostics from the exhaustive Rust tests."""

from argparse import ArgumentParser
from pathlib import Path


def extract(path):
    keys = (
        "n",
        "p",
        "trace",
        "heads",
        "fixed",
        "end",
        "issued",
        "peaks",
        "online",
        "external",
        "delta",
        "workspace",
        "work",
        "word",
    )
    result = []
    for line in path.read_text().splitlines():
        if not line.startswith("diagonal n="):
            continue
        _, *fields = line.split()
        pairs = [part.split("=") for part in fields]
        row = dict(pairs)
        if len(fields) != len(keys) or set(row) != set(keys):
            raise ValueError("invalid fields")
        result.append(row)
    return keys, result


def check(rows):
    configurations = [
        (str(n), policy, trace)
        for n in (4, 8, 16, 32)
        for policy in ("Paired", "Credit", "Sliced", "Funded")
        for trace in ("false", "true")
    ]
    for row, config in zip(rows, configurations, strict=True):
        if (row["n"], row["p"], row["trace"]) != config:
            raise ValueError("missing or reordered case")
        n = int(row["n"])
        a, b, best = map(int, row["peaks"].split(","))
        fixed, final, issued, online, external, delta = (
            int(row[k])
            for k in ("fixed", "end", "issued", "online", "external", "delta")
        )
        if (
            int(row["heads"]) != 2 * n - 2
            or not fixed <= final <= best <= min(a, b, online, external)
            or max(a, b, online, external) > issued
            or external - fixed > 2 * (best - fixed)
            or online - fixed > 2 * (best - fixed) + delta
            or delta > best - fixed
            or int(row["workspace"]) < 65536
            or len(row["word"]) != 2 * n - 2
            or row["word"].count("R") != n - 1
            or row["word"].count("C") != n - 1
            or min(map(int, row["work"].split(","))) < 0
        ):
            raise ValueError("inconsistent profile")


def panel(path):
    keys, result = extract(path)
    check(result)
    return (
        "\n".join(["\t".join(keys), *("\t".join(r[k] for k in keys) for r in result)])
        + "\n"
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--match", type=Path)
    args = parser.parse_args()
    table = panel(args.log)
    if args.match:
        if table != args.match.read_text():
            raise ValueError("changed references, occupancy or plan")
    else:
        print(table, end="")
