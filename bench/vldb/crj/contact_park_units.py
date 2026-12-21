"""Audit grouped obligations, exact online payments and all captured allocation cuts."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from contact_demo import require
from contact_memory import accounting
from contact_memory_units import FRONTIERS
from contact_mixed_units import compare
import contact_park as study
import contact_park_model as model
from contact_rent_yago import archive, read

TRIAL = re.compile(r"contact_park(_pressure)? ([\w-]+) (\d+) (Row|Column) (?:(\d+) )?(\{.*\})$")


def collect(log):
    text = log.read_text()
    require("test result: ok." in text, "failed native test")
    for line in text.splitlines():
        if match := TRIAL.search(line):
            pressure, name, n, sweep, limit, blob = match.groups()
            require(bool(pressure) == bool(limit), "ambiguous pressure control")
            yield dict(
                family=name,
                n=int(n),
                column=sweep == "Column",
                limit=int(limit) if limit else None,
                receipt={k: v for k, v in json.loads(blob).items() if not k.endswith("_ns")},
            )


def required(records):
    """Each family tries the two measured peaks and each predecessor budget."""
    for name, sizes in model.CASES.items():
        caps = {
            row["receipt"]["peak_bytes"] - loss
            for row in records
            if len(sizes) > 1
            and row["family"] == name
            and row["n"] == max(sizes)
            and not row["column"]
            and row["limit"] is None
            for loss in (0, 1)
        }
        for plan in model.PLANS:
            for n in sizes:
                for column in (False, True):
                    yield name, n, column, plan, None
            for cap in caps:
                yield name, max(sizes), False, plan, cap


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong source")
    require(set(data["runs"]) == set(FRONTIERS), "missing directory")
    totals = Counter()
    payments = {}
    for layout, records in data["runs"].items():
        expected = set(required(records))
        seen = set()
        for row in records:
            name, n, column, d, limit = (
                row[k] for k in ("family", "n", "column", "receipt", "limit")
            )
            plan = d["contact_policy"]
            key = name, n, column, plan, limit
            require(key in expected and key not in seen, "unexpected or duplicate record")
            seen.add(key)
            require(
                d["frontier"] == FRONTIERS[layout] and d["inverse"] == column, "wrong physical scan"
            )
            require(0 < d["peak_bytes"] <= (limit if limit else 16 << 20), "over budget")
            require(d["window_bytes"] == 8 * n, "wrong row opening charge")
            require(not d["contact_index_declined"], "no linked index")
            accounting(d, 16)
            study.accounting(d)
            failed = d["fallback"]
            require(not failed or limit is not None, "unexpected refusal")
            proof, stats = model.replay(name, n, column, plan, d["events"] if failed else None)
            compare(d, proof, stats)
            if plan == "park":
                for k in study.COUNTERS:
                    require(d["park_" + k] == stats["park_" + k], f"wrong {k}")
            if failed:
                totals["refused"] += 1
                continue
            totals["complete"] += 1
            paid = proof["paid_sha256"], d["events"]
            require(payments.setdefault((name, n, column), paid) == paid, "different payments")
            opt = model.optimum(name, n)
            require(opt <= d["events"] <= 2 * opt, "event ratio violated")
            if not column:
                require(
                    (d["events"], d["pairs"]) == model.formula(name, n, plan == "park"),
                    "wrong row cost",
                )
        require(seen == expected, "missing captures")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", nargs=3, type=Path, metavar=("CONTROL", "ORDERED", "LIMITED"))
    args = parser.parse_args()
    if args.capture:
        runs = {k: list(collect(p)) for k, p in zip(FRONTIERS, args.capture, strict=True)}
        archive(dict(source=study.SOURCE, tree=study.TREE, runs=runs), args.archive)
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
