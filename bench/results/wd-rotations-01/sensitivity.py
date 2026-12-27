"""Independent all-ten sensitivity check on the pinned WDBench rotation release."""
from argparse import ArgumentParser
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from math import prod
from pathlib import Path

SESSION_SHA = "72521f062b75dd1d30b5cf855d426483af6c74d584cab86296949abcde5a7418"
MODES = ("ids", "http")
CACHES = ("cold", "repeat")
POLICIES = ("baseline", "forward", "heuristic", "meeting", "reverse", "paired", "independent")
CASES = tuple(f"c2rpqs/{i}" for i in (123, 124, 125, 126, 127, 129, 132, 133, 234, 143))
BLOCKS = range(7)
STRATA = (("common", CASES[:-1]), ("added", CASES[-1:]), ("all", CASES))


def indexed(raw):
    if sha256(raw).hexdigest() != SESSION_SHA:
        raise ValueError("expected the complete measured projection")
    table = {}
    for line in raw.splitlines():
        group = json.loads(line)
        mode = group["mode"]
        for cell in group["samples"]:
            key = mode, group["cache"], group["policy"], group["block"], cell["case"]
            if key in table or cell["mode"] != mode:
                raise ValueError("ambiguous cell")
            excluded = key[2] == "baseline" and key[4] == "c2rpqs/143"
            grade = ("timeout", "incomplete") if excluded else ("ok", "match")
            if (cell["status"], cell["reference"]) != grade:
                raise ValueError("different cohort")
            table[key] = None if excluded else cell[mode + "_ns"]
    if set(table) != set(product(MODES, CACHES, POLICIES, BLOCKS, CASES)):
        raise ValueError("incomplete design")
    return table


def geom(ratios):
    with localcontext() as ctx:
        ctx.prec = 60
        value = prod(ratios)
        root = (Decimal(value.numerator) / value.denominator) ** (Decimal(1) / len(ratios))
        return f"{root:.9f}"


def sensitivity(raw):
    panel = indexed(raw)
    rows = ["api\tcache\tcontrol\tsubset\tqueries\tspeedup\twins\tties\tlosses\t"
            "control_ns\tmeeting_ns\tmin_without_one\tmax_without_one\tblock_ratios"]
    for mode, state, control in product(MODES, CACHES, POLICIES):
        if control == "meeting":
            continue
        for subset, queries in STRATA:
            if subset != "common" and control == "baseline":
                continue
            totals = {}
            for role in (control, "meeting"):
                totals[role] = [sum(panel[mode, state, role, b, q] for q in queries) for b in BLOCKS]
                if min(totals[role]) <= 0:
                    raise ValueError("nonpositive block")
            ratio = [Fraction(x, y) for x, y in zip(totals[control], totals["meeting"], strict=True)]
            omit = [geom(ratio[:b] + ratio[b + 1:]) for b in BLOCKS]
            fields = [mode, state, control, subset, len(queries), geom(ratio),
                      sum(x > 1 for x in ratio), ratio.count(1), sum(x < 1 for x in ratio),
                      sum(totals[control]), sum(totals["meeting"]),
                      min(omit, key=Decimal), max(omit, key=Decimal),
                      ",".join(geom([x]) for x in ratio)]
            rows.append("\t".join(map(str, fields)))
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("sessions", type=Path)
    args = cli.parse_args()
    print(sensitivity(args.sessions.read_bytes()), end="")
