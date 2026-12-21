"""Replay fixed matching complements and check all refusal and success fields."""

from argparse import ArgumentParser
import csv
import io
from pathlib import Path
import sys

from lifetimes import Matrix
from online import run

CASES = {
    (32, "false"): (list(range(32)), (384 << 10, 338317)),
    (32, "true"): (list(range(32)), (640 << 10,)),
    (4, "false"): ([2, 3, 1, 0], (110 << 10,)),
    (8, "false"): ([0, 1, 2, 5, 7, 6, 4, 3], (128 << 10,)),
}


def expected(omitted, proof, fixed, supplied):
    n = len(omitted)
    # Reconstruct the measured Darwin allocation pattern. Each cursor
    # seeds once and creates the position index at its sole missing pair.
    keep = 3216 if proof else 0
    seed = 2192 + keep

    def growth(x):
        return [seed + 5440 * (j >= x) for j in range(n)]

    a = [growth(j) for j in omitted]
    b = [growth(omitted.index(i)) for i in range(n)]
    fees = [keep] * n
    bills = Matrix.measure(a, b, [[0] * n for _ in a])
    refunds = tuple([seed + 5440 - keep] * n)
    model = Matrix(bills.acquire, refunds, refunds)
    rows, cols = model.sweeps()
    best, word = model.optimize()
    charges = dict(
        rows=rows,
        columns=cols,
        online=run(a, b, fees, fees)[0],
        external=run(a, b, fees, fees, True)[0],
        supplied=model.cost(model.expand(supplied)),
        oracle=best,
    )
    return {k: fixed + v for k, v in charges.items()}, word, fixed + 2 * n * keep


def parse(line):
    parts = line.split()[1:]
    result = dict(part.split("=") for part in parts)
    if len(result) != len(parts):
        raise ValueError("duplicate fields")
    return result


def select(path):
    raw = path.read_text().splitlines()
    controls = iter(parse(t) for t in raw if t.startswith("control n="))
    cuts = iter(parse(t) for t in raw if t.startswith("cut n="))
    for (size, trace), (missing, caps) in CASES.items():
        proof = trace == "true"
        mass = sum(
            (1 + i % 3) * (1 + j % 5)
            for i, absent in enumerate(missing)
            for j in range(size)
            if absent != j
        )
        top = next(controls)
        charges, word, retained = expected(
            missing, proof, int(top["fixed"]), top["supplied"]
        )
        prior = max(charges["rows"], int(top["workspace"]) + retained)
        if (
            (int(top["n"]), top["proof"]) != (size, trace)
            or int(top["retained"]) != retained
            or int(top["profile"]) != charges["rows"]
            or int(top["prior"]) != prior
            or int(top["planner_reads"]) != 0
            or int(top["optimum"]) != charges["oracle"]
            or top["word"] != word
        ):
            raise ValueError("inconsistent plan")
        for policy, peak in charges.items():
            for cap in caps:
                row = next(cuts)
                key = (int(row["n"]), row["proof"], row["policy"], int(row["cap"]))
                if key != (size, trace, policy, cap) or int(row["peak"]) != peak:
                    raise ValueError("different profile or order")
                bound = int(row["bound"])
                edges = size * (size - 1)
                if peak <= cap:
                    valid = (
                        row["status"] == "ok"
                        and int(row["mass"]) == mass
                        and int(row["edges"]) == edges
                        and int(row["paths"]) == (edges if proof else 0)
                        and not bound
                        and row["read"] == top["read"]
                    )
                else:
                    valid = (
                        row["status"] == "refused"
                        and row["mass"] == row["edges"] == row["paths"] == "-"
                        and cap < bound <= peak
                        and 0 < int(row["read"]) <= int(top["read"])
                    )
                if not valid:
                    raise ValueError("inconsistent completion")
                yield row | dict(
                    fixed=top["fixed"],
                    profile=top["profile"],
                    retained=retained,
                    profile_reads=top["read"],
                    workspace=top["workspace"],
                    planner_writes=top["planner_buffered"],
                    prior_peak=prior,
                    optimum=top["optimum"],
                    supplied=top["supplied"],
                    optimum_word=word,
                )
    if next(cuts, None) or next(controls, None):
        raise ValueError("extra record")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("log", type=Path)
    cli.add_argument("--match", type=Path)
    args = cli.parse_args()
    rows = list(select(args.log))
    buf = io.StringIO()
    writer = csv.DictWriter(buf, list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    if args.match is None:
        sys.stdout.write(buf.getvalue())
    elif buf.getvalue() != args.match.read_text():
        raise ValueError("different results")


if __name__ == "__main__":
    main()
