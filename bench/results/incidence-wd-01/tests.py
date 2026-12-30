"""Check that the semantic audit detects counterexamples after file authentication."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v


def reject(expected, action, *args):
    try:
        action(*args)
    except ValueError as err:
        if str(err) == expected:
            return
        raise
    raise RuntimeError(f"accepted {expected}")


def main():
    census, meta, runs, refs = v.load()
    sweeps = meta["sweeps"]
    ids, seg, http, _ = runs

    def check(row, error, **updates):
        pos, slot = row["position"], row["sweep"]
        reject(error, v.ex.verify_row, {**row, **updates}, pos, slot,
               refs[pos-1], v.ex.SCHEDULE[slot][0])

    check(seg[137], "invented query latency", wall_ns=0)
    check(seg[136], "graded failure", answer=0)
    check(seg[136], "read abort", aborted=False)
    check(seg[0], "authority grade", primary="unverified")
    check(next(x for x in http if x["status"] == "client_timeout"),
          "native clock on aborted read", native_ns=1)
    check(next(x for x in ids if x["status"] == "oversized_rows"),
          "embedded row cap", reported_rows=100_000)
    check(next(x for x in http if x["status"] == "oversized_rows"),
          "HTTP body row cap", observed_rows=100_000)

    alt = seg.copy()
    alt[136] = dict(seg[136], worker_exit=-15)
    reject("halt", v.check_halt, [ids, alt, *runs[2:]], sweeps)
    alt[136] = dict(seg[136], start=1)
    reject("worker boundary", v.ledger, alt, sweeps[1], meta["design"]["limits"])
    altered = dict(sweeps[1], child={**sweeps[1]["child"], "rss_peak": 0})
    reject("process totals", v.ledger, seg, altered, meta["design"]["limits"])

    alt = ids.copy()
    alt[1129] = dict(ids[1129], blank_nodes=0)
    bad = [alt, *runs[1:]]
    reject("target shape or grade", list, v.targets(bad, refs))
    reject("answer label", v.ex.report, census["plan"], refs, sweeps, bad, census["final"])
    reject("duplicate key", v.ex.parse, b'{"assigned": 0, "assigned": 2658}')
    print("Rejected 13 in-memory changes.")


if __name__ == "__main__":
    main()
