"""Check all full and interrupted weighted suffix captures against a literal graph."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from contact_demo import require
from contact_memory import accounting
from contact_memory_units import FRONTIERS
import contact_mixed as trial
import contact_mixed_model as model
from contact_rent_yago import archive, read

TRIAL = re.compile(r"contact_mixed(_pressure)? (\w+) (\d+) (Row|Column) (?:(\d+) )?(\{.*\})$")
CONTACT = (
    "negative_pairs",
    "closed_columns",
    "closed_rows",
    "replaced_pairs",
    "forward_pairs",
    "future_pairs",
)
SUFFIX = ("columns", "hits", "misses")
GROUPS = ("opened", "labels", "expired", "prepaid")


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


def required():
    for name, sizes in model.CASES.items():
        for n in sizes:
            for plan in model.PLANS:
                yield name, n, False, plan, None
                if name in ("sparse", "dense"):
                    yield name, n, True, plan, None
                    if n == 127:
                        for offset in (0, 1):
                            yield name, n, False, plan, offset


def compare(d, proof, stats):
    keys = ["pairs", *("contact_" + k for k in CONTACT)]
    if d["contact_policy"] != "trim":
        keys.extend("saturation_" + k for k in SUFFIX)
    if d["contact_policy"] not in ("trim", "saturate"):
        keys.extend("saturation_" + k for k in GROUPS)
    for k in keys:
        require(d[k] == stats[k], f"different counter {k}")
    require(all(d[k] == val for k, val in proof.items()), "different proof digest")


def verify(data):
    require((data["source"], data["tree"]) == trial.PANEL.pin, "wrong source")
    require(set(data["runs"]) == set(FRONTIERS), "missing discovery directory")
    expected = set(required())
    totals = Counter()
    payments = {}
    for layout, records in data["runs"].items():
        peaks = {
            r["family"]: r["receipt"]["peak_bytes"]
            for r in records
            if r["n"] == 127
            and not r["column"]
            and r["limit"] is None
            and r["receipt"]["contact_policy"] == "mixed"
        }
        seen = set()
        for row in records:
            name, n, column, d, limit = (
                row[k] for k in ("family", "n", "column", "receipt", "limit")
            )
            offset = None if limit is None else peaks[name] - limit
            plan = d["contact_policy"]
            key = name, n, column, plan, offset
            require(key in expected and key not in seen, "unexpected or duplicate record")
            seen.add(key)
            require(
                d["frontier"] == FRONTIERS[layout] and d["inverse"] == column, "wrong physical scan"
            )
            require(0 < d["peak_bytes"] <= (limit if limit else 16 << 20), "over budget")
            require(not d["contact_index_declined"], "declined grouped roster")
            require(d["window_bytes"] == 8 * n, "wrong row opening charge")
            require(
                d.get("saturation_bytes", 0) == (0 if plan == "trim" else 4 * n),
                "wrong suffix bytes",
            )
            accounting(d, 16)
            trial.witness(d, n)
            failed = d["fallback"]
            require(not failed or limit is not None, "unexpected refusal")
            cut = d["events"] if failed else None
            proof, stats = model.replay(name, n, column, plan, cut)
            compare(d, proof, stats)
            if failed:
                totals["refused"] += 1
                continue
            totals["complete"] += 1
            payment = (proof["paid_sha256"], proof["events"])
            require(
                payments.setdefault((name, n, column), payment) == payment, "different paid work"
            )
            opt = model.optimum(name, n)
            require(opt <= d["events"] <= 2 * opt, "event ratio violated")
            if column:
                continue
            require(
                d["pairs"] == model.calls(name, n)[model.PLANS.index(plan)], "formula for calls"
            )
            if name in ("sparse", "dense"):
                events = 8 * n if name == "sparse" else 2 * n * n
                require(d["events"] == events, "formula for payments")
                if plan == "mixed":
                    require(d["saturation_prepaid"] == n * (n - 1), "incomplete future coverage")
                    require(
                        stats["peak_reverse"] == (n + 3 if name == "sparse" else 2 * n - 1),
                        "peak formula",
                    )
        require(seen == expected, "missing native cases")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", nargs=3, type=Path, metavar=("CONTROL", "ORDERED", "LIMITED"))
    args = parser.parse_args()
    if args.capture:
        runs = {k: list(collect(p)) for k, p in zip(FRONTIERS, args.capture, strict=True)}
        archive(dict(source=trial.SOURCE, tree=trial.TREE, runs=runs), args.archive)
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
