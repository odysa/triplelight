"""Fixture control. Change local copies in memory only."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import analyze
from schedule import population, read, require


def main(path):
    raw = read(path, "f8e65f3a792510bb82713a791c721ebe09d9c572c105c8b61785f688227b3da8")
    rows = population(True)

    def ledger():
        return [json.loads(line) for line in raw.splitlines()]

    def rejected(records):
        status, _ = analyze(rows, records, True)
        require(not status["passed"] and status["failures"], "silent disagreement")

    wrong = ledger()
    wrong[1]["records"][0]["coarse"]["value"][0] ^= 1
    rejected(wrong)
    wrong = ledger()
    x = wrong[2]["records"][0]["seg"]
    x.pop("value")
    x["error"] = "probe budget"
    rejected(wrong)
    wrong = ledger()
    for arm in ("oracle", "seg", "coarse"):
        next(op for op in wrong[3]["records"] if op["op"] == "member_hit")[arm][
            "value"
        ] = False
    rejected(wrong)
    for case in ("request", "frame", "meter"):
        wrong = ledger()
        if case == "request":
            wrong[5]["records"].pop()
        elif case == "frame":
            wrong.pop()
        else:
            wrong[0]["records"][0]["seg"]["cost"]["bytes"] += 1
        try:
            analyze(rows, wrong, True)
        except ValueError:
            continue
        raise ValueError("failed to reject altered " + case)
    print("Fixture ledger pin and six discrepancy checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
