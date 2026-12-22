"""Check the high-weight boundary family without touching the full demand grid."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from contact_demo import require
import contact_memory as memory
from contact_memory_units import FRONTIERS
from contact_park_units import collect
import contact_thread_units as prior_units
from contact_rent_yago import archive, read
import contact_wide as study
import contact_wide_model as model

ROW = re.compile(r"contact_wide (missing|deep) (\d+) (\d+) (full|\d+) (\{.*\})$")
PLANS = ("thread", "wide")


def high(path):
    text = path.read_text()
    require("test result: ok." in text, "failed native command")
    for line in text.splitlines():
        if match := ROW.search(line):
            name, n, count, cap, body = match.groups()
            yield dict(
                family=name,
                n=int(n),
                count=int(count),
                cap=None if cap == "full" else int(cap),
                receipt={k: v for k, v in json.loads(body).items() if not k.endswith("_ns")},
            )


def small(rows, references):
    def key(r):
        return r["family"], r["n"], r["column"], r["limit"], r["receipt"]["contact_policy"]

    expected = {key(r): r["receipt"] for r in references}
    seen = set()
    for row in rows:
        k = key(row)
        d = row["receipt"]
        require(k not in seen, "duplicate small control")
        seen.add(k)
        study.counters(d)
        if k[-1] == "wide":
            ref = expected[(*k[:-1], "thread")]
            study.compare(d, ref)
        else:
            require(d == expected[k], "control changed")
    new = {(*k[:-1], "wide") for k in expected if k[-1] == "thread"}
    require(seen == set(expected) | new, "missing or unexpected controls")


def validate(row, layout):
    n = row["n"]
    d = row["receipt"]
    cap = row["cap"]
    positive = row["family"] == "deep"
    require(row["family"] in ("missing", "deep") and n in (65535, 65536, 65537), "bad graph")
    require(d["contact_policy"] in PLANS and d["frontier"] == FRONTIERS[layout], "wrong worker")
    total = (2**64 - 1) // n * n
    require(
        row["count"] == model.count(n, positive) and d["rows"] == total, "miscounted multiplicity"
    )
    require(not d["inverse"] and d["sources"] == d["targets"] == n, "wrong support")
    require(0 < d["peak_bytes"] <= (cap or 256 << 20), "request exceeded budget")
    require(not d["contact_index_declined"], "unsupported early skip")
    require(not d["fallback"] or cap is not None, "refused full experiment")
    memory.accounting(d, 256)
    study.counters(d)
    cut = d["events"] if d["fallback"] else None
    if cut is not None:
        require(
            cut == 6 * n and d["pairs"] == d["park_count"] == n - 1, "unexpected refusal boundary"
        )
    proof = model.replay(n, positive, cut, after=cut is not None)
    require(all(d[k] == v for k, v in proof.items()), "wrong tape, interruption or decision digest")
    if cut is not None:
        return
    require(d["contact_groups"] == n and d["park_count"] == n, "missing deadlines")
    require(d["pairs"] == (2 * n if positive else n + 1), "wrong explicit count")
    require(d["events"] == 6 * n + 4 and 4 * n + 4 <= d["events"] <= 2 * (4 * n + 4), "wrong price")
    require(
        d["park_peak"] == n and d["park_resumed"] == (n if positive else 1), "premature discharge"
    )
    require(d["park_skipped"] == (0 if positive else n - 1), "lost cancellation")
    require(d["park_negative"] == int(not positive), "wrong negative")
    require(d["contact_bulk"] + d["pairs"] == n * n, "missing pairs")
    if d["thread_active"]:
        require(
            (d["thread_drains"], d["thread_passes"], d["thread_moved"]) == (1, 0, 0),
            "ordered list resorted",
        )


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "unmatched build")
    prior = read(study.PRIOR / "units.json.gz")
    prior_units.verify(prior)
    totals = Counter()
    require(set(data["runs"]) == set(FRONTIERS), "missing directory")
    for name, part in data["runs"].items():
        small(part["tiny"], prior["runs"][name])
        totals["small"] += len(part["tiny"])
        require(len(part["first"]) == 2, "missing breakpoint")
        for r, k in zip(part["first"], PLANS, strict=True):
            require(
                (r["family"], r["n"], r["cap"], r["receipt"]["contact_policy"])
                == ("missing", 65536, None, k),
                "wrong breakpoint",
            )
            validate(r, name)
            totals["first"] += 1
    table = {}
    for row in data["boundary"]:
        validate(row, "control")
        d = row["receipt"]
        k = (row["family"], row["n"], row["cap"], d["contact_policy"])
        require(k not in table, "duplicate high control")
        table[k] = d
        totals["refused" if d["fallback"] else "complete"] += 1
    expected = set()
    for name in ("missing", "deep"):
        for n in (65535, 65536, 65537):
            control, wide = (table[name, n, None, k] for k in PLANS)
            study.compare(wide, control)
            caps = {None}
            if n == 65536:
                caps.update(d["peak_bytes"] - loss for d in (control, wide) for loss in (0, 1))
            expected.update((name, n, cap, p) for p in PLANS for cap in caps)
    require(set(table) == expected, "incomplete threshold matrix")
    for r in data["runs"]["control"]["first"]:
        d = r["receipt"]
        require(table["missing", 65536, None, d["contact_policy"]] == d, "repeat drift")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--capture", type=Path, nargs=4, metavar=("CONTROL", "ORDERED", "LIMITED", "MATRIX")
    )
    args = parser.parse_args()
    if args.capture:
        *files, matrix = args.capture
        runs = {
            k: dict(tiny=list(collect(p)), first=list(high(p)))
            for k, p in zip(FRONTIERS, files, strict=True)
        }
        archive(
            dict(source=study.SOURCE, tree=study.TREE, runs=runs, boundary=list(high(matrix))),
            args.archive,
        )
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
