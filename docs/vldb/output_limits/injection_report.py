"""Apply frozen branch witnesses to the historical and nullable output exclusions by assignment."""

import argparse
from pathlib import Path

from . import archived, costs, identity_report, union
from ..injection import bounds
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest

INITIAL = "b5d59d1d42fa29115da708a0968cb1331282a89b993d6bccbe6350930a566861"


def claims(checkout):
    raw = (bounds.EVIDENCE / "initial.json").read_bytes()
    require(digest(raw) == INITIAL, "changed injection source")
    result, missing, violations, _ = bounds.solve(checkout)
    require(not violations and encoded(result) == raw and result["ceiling"] == costs.ROWS,
            "injection replay disagrees")
    over = {k: row["best"].lower for k, row in missing.items() if row["best"].lower > costs.ROWS}
    check = result["lower_bounds"]["best"]
    require(check["above"] == len(over) and check["over_sha256"] == digest(bounds.canonical(sorted(over))),
            "wrong target set")
    return over, dict(source=INITIAL, eligible=len(missing), over=len(over), assignment=check["over_sha256"],
                      witnesses=result["proof_sha256"], floors=digest(encoded(sorted(over.items()))))


def add(sources, diagonal, injection):
    values, proof = diagonal
    extra, transfer = injection
    original = identity_report.add(sources, values, proof)
    matched = {key for key in values.keys() & extra.keys() if values[key] > costs.ROWS}
    checks = dict(transfer, overlap=len(matched), overlap_sha256=digest(encoded(sorted(matched))))
    return identity_report.add(original, extra, checks, name="injection")


def replay(checkout):
    sources = archived.inputs(checkout)
    combined = add(sources, identity_report.bounds(checkout), claims(checkout))
    return union.summarize(combined)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, replay(args.checkout))
