"""Replay the new native release controls and their interrupted prefixes."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from contact_demo import require
import contact_memory as study
import contact_memory_model as model
from contact_rent_yago import archive, read

TRIAL = re.compile(r"contact_reclaim(_pressure)? (\w+) (\d+) (\d+) (\w+) (?:(\d+) )?(\{.*\})$")
FRONTIERS = {"control": "hash", "ordered": "ordered", "limited": "limited"}


def cases():
    for kind, n, d in (
        ("disjoint", 3, 2),
        ("disjoint", 64, 8),
        ("disjoint", 192, 31),
        ("cycles", 7, 17),
        ("saturated", 3, 0),
        ("saturated", 32, 0),
        ("saturated", 127, 0),
    ):
        for col in (False, True):
            for plan in study.ARMS:
                yield kind, n, d, col, False, plan
                if kind == "disjoint" and n > 3 and plan in study.ARMS[:2]:
                    yield kind, n, d, col, True, plan
    for pressure in (False, True):
        yield "opening", 38, 0, False, pressure, "contact-stream"


def collect(log):
    text = log.read_text()
    require("test result: ok." in text, "failed native test")
    rows = []
    for line in text.splitlines():
        if not (match := TRIAL.search(line)):
            continue
        pressure, kind, n, d, sweep, limit, body = match.groups()
        require(sweep in ("Row", "Column") and bool(limit) == bool(pressure), "invalid control")
        dispatch = {k: v for k, v in json.loads(body).items() if not k.endswith("_ns")}
        rows.append(
            dict(
                family=kind,
                n=int(n),
                depth=int(d),
                column=sweep == "Column",
                limit=int(limit) if limit else None,
                receipt=dispatch,
            )
        )
    return rows


def validate(case, receipt):
    family, n, depth, column, pressure, plan = case
    if family == "opening":
        expected = model.opening(n, pressure)
        require(receipt["contact_index_declined"] == pressure, "wrong index admission")
        require(receipt["window_resumed"] == n + int(pressure), "paid empty or unprobed row lost")
        require(receipt["contact_unopened"] == 1, "unprobed incorrectly charged")
        require(receipt["pairs"] == (n * (n + 2) if pressure else 1), "unexpected fallback calls")
    elif family == "disjoint":
        cut = receipt["events"] if receipt["fallback"] else None
        expected = model.chains(n, depth, column, cut)
        if not cut:
            require(receipt["pairs"] == n, "missed diagonal")
            require(receipt["events"] == 2 * n * (2 * depth + 1), "wrong chain length")
            require(receipt["contact_negative_pairs"] == n, "wrong negative graph")
            if plan in ("contact-reclaim", "contact-trim", "contact-saturate"):
                require(receipt["reclaim_marked"] == n * depth, "unreclaimed closed tapes")
    else:
        saturated = plan == "contact-saturate"
        expected = model.replay(family, n, depth, column, saturated)
        if family == "saturated" and not column:
            require(expected == model.clique(n, saturated), "closed form disagrees with BFS")
            require(receipt["events"] == 2 * n * n, "wrong clique traversal")
            require(
                receipt["pairs"] == n + (0 if saturated else (n - 1) * (n - 2)),
                "wrong cache suppression",
            )
            if saturated:
                require(
                    receipt["saturation_hits"] == n * (n - 1) and not receipt["saturation_misses"],
                    "missing direct hit",
                )
                require(receipt["contact_future_pairs"] == n * (n - 1), "incorrect prepaid suffix")
                require(receipt["reclaim_marked"] == n * n, "lost satisfied discovery")
    require(
        expected == (receipt["paid_sha256"], receipt["demand_sha256"], receipt["events"]),
        f"different order or work for {case!r}",
    )


def verify(data):
    require((data["source"], data["tree"]) == study.PANEL.pin, "wrong source")
    require(set(data["runs"]) == set(FRONTIERS), "missing directory mode")
    expected = set(cases())
    totals = Counter()
    for config, records in data["runs"].items():
        seen = {}
        for item in records:
            d = item["receipt"]
            pressure = item["limit"] is not None
            case = (
                item["family"],
                item["n"],
                item["depth"],
                item["column"],
                pressure,
                "contact-" + d["contact_policy"],
            )
            require(case in expected and case not in seen, "omitted or duplicated control")
            require(d["frontier"] == FRONTIERS[config], "wrong discovery directory")
            require(d["inverse"] == item["column"], "transposition lost")
            cap = item["limit"] if pressure else 16 << 20
            require(0 < d["peak_bytes"] <= cap, "over budget")
            study.accounting(d, 16)
            require(
                d["fallback"] == (pressure and d["contact_policy"] == "compact"),
                "unexpected failure status",
            )
            validate(case, d)
            totals["refused" if d["fallback"] else "complete"] += 1
            seen[case] = item
        require(set(seen) == expected, "incomplete unit panel")
        for (kind, n, depth, column, pressure, plan), item in seen.items():
            if kind == "disjoint" and pressure:
                full = seen[kind, n, depth, column, False, "contact-reclaim"]["receipt"]
                require(full["peak_bytes"] == item["limit"], "different pressure cap")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--capture", nargs=3, metavar=("CONTROL", "ORDERED", "LIMITED"), type=Path)
    args = parser.parse_args()
    if args.capture:
        runs = {name: collect(log) for name, log in zip(FRONTIERS, args.capture, strict=True)}
        archive(dict(source=study.SOURCE, tree=study.TREE, runs=runs), args.archive)
    print(verify(read(args.archive)))


if __name__ == "__main__":
    main()
