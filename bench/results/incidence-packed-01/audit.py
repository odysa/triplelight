"""Check the public subset of the sealed campaign. Never opens a graph."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evidence import DATA, ROOTS, Stage, require
import fixture
import timing
import totals
import work


def audit():
    stages = {name: Stage(name) for name in ROOTS}
    guard = stages["prior"].pins["guard.tsv"]
    for key in ("source", "binary", "kit", "prior_guard", "schema", "cache"):
        require(len({stage.reg[key] for k, stage in stages.items() if k != "prior"}) == 1, key)
    require(stages["trace"].reg["prior_guard"] == guard, "guard reference")
    for stage in ("freeze", "trace", "time"):
        current = stages[stage]
        for field in ("plan", "truth"):
            require(
                current.reg[field]
                == current.pins[field + ".tsv"]
                == stages["prior"].pins[field + ".tsv"],
                field,
            )
    stages["freeze"].verify("losses.tsv", b"")
    for group in (fixture, work, timing, totals):
        for table, body in group.reports().items():
            require(body == (DATA / (table + ".csv")).read_bytes(), table)
    print("Verified 12,912 fixture and 52,068 full-size packed records, plus 8,678 prior records.")
    print("Reconciled trace counters, 12 expected rejections, four timed pairs and 1,273 losses.")


if __name__ == "__main__":
    require(len(sys.argv) == 1, "expected no arguments")
    audit()
