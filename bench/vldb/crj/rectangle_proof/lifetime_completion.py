"""Reprice four archived head-pair examples with a sparse witness."""
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

from .lifetime_activation import Activation
from .lifetime_release import commands, peak


def _plan(n, proof, trials, solver):
    missing = {4: [2, 3, 1, 0], 8: [0, 1, 2, 5, 7, 6, 4, 3], 32: list(range(32))}[n]
    keep = 3216 if proof else 0
    seed = 2192+keep
    growth = Counter()
    reverse = Counter()
    for i, j in enumerate(missing):
        growth[i, 0] += seed
        reverse[0, j] += seed
        growth[i, j] += 5440
        reverse[i, j] += 5440
    ledger = [(i, j, growth[i, j], reverse[i, j]) for i, j in sorted(growth.keys() | reverse.keys())]
    rest = [keep]*n, [keep]*n
    oracle = solver(n, n, ledger, rest)
    cap = oracle.exact()
    word = oracle.word(cap)
    if word is None or oracle.word(cap-1) is not None:
        raise ArithmeticError("unverified cap")
    strips = commands(word)
    fixed = int(trials[0]["fixed"])
    retained = fixed+2*n*keep
    for row in trials:
        if (int(row["fixed"]) != fixed or int(row["retained"]) != retained or
                cap+fixed != int(row["optimum"])):
            raise ArithmeticError("archived prices")
        for plan in (strips, row["supplied"], row["optimum_word"]):
            full = plan.lower()+"rc"
            if (full.count("r") != n or full.count("c") != n or
                    peak(full, ledger, rest) != cap):
                raise ArithmeticError("strip price")
    return dict(n=n, proof=proof, ledger=len(ledger), trials=len(trials),
                fixed=fixed, variable=cap, minimum=fixed+cap, retained=retained,
                supplied=trials[0]["supplied"], witness=strips,
                caps=sorted({int(row["cap"]) for row in trials}))


def verify(blob, solver=Activation):
    digest = sha256(blob).hexdigest()
    if digest != "e37786f83e24a71ca9e7eab414965e7b5bd378f133fcbb30164e82abe48f552c":
        raise ValueError("expected the 9427393b9 completion panel")
    teams = {}
    for row in csv.DictReader(io.StringIO(blob.decode()), delimiter="\t"):
        key = int(row["n"]), row["proof"] == "true"
        teams.setdefault(key, []).append(row)
    return dict(commit="9427393b9e2628fa8f863f608416468895324c58", sha256=digest,
                profiles=[_plan(n, proof, group, solver) for (n, proof), group in teams.items()])


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).read_bytes()), indent=2))
