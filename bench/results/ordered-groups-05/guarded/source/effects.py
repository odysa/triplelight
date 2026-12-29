"""Link logical append counts to measured coalesced runs and scatter passes, without using timings."""

import csv
import json
import re
from collections import Counter
from pathlib import Path

import normalize
from normalize import panel
from truth import require


def read(folder, name):
    with (folder / f"{name}.tsv").open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t", strict=True)
        require(rows.fieldnames == normalize.FIELDS[name].split(), name + " header")
        for row in rows:
            require(None not in row and None not in row.values(), name + " row")
            yield row


def expected_calls(refs):
    for diag in True, False:
        name = "diagnostic" if diag else "timed"
        for job in panel.jobs(diag):
            for sweep in range(2):
                for position, key in enumerate(panel.keys(refs, job["block"])):
                    yield (
                        name,
                        str(job["block"]),
                        job["api"],
                        job["arm"],
                        str(sweep),
                        str(position),
                        key,
                    )


def fields(names, values):
    return " ".join(f"{k}={v}" for k, v in zip(names.split(), values.split(","), strict=True))


def expand(row):
    route = row["route"]
    tags = ["BRIDGE190 Bits Few " + row["bridge"].replace(",", " ")]
    if route == "fallback":
        tags.append("BRIDGE190 fallback")
    if row["packed"]:
        tags.append(
            "ORDERED223 packed " + fields("rows runs keys distinct varying passes", row["packed"])
        )
    if row["group"]:
        names = "rows matches encoded"
        if route in {"guarded-packed", "weighted"}:
            names += " weighted pushes"
        if route in {"guarded", "observed"}:
            names += " inner runs mixed"
        tags.append(f"GROUP253 {route} " + fields(names, row["group"]))
    return tags


def lookup(folder, name, index):
    rows = list(read(folder, name))
    require(
        [row[index] for row in rows] == [str(i) for i in range(len(rows))],
        "dictionary IDs",
    )
    return {r[index]: r for r in rows}


def compare(folder, refs):
    """Validate every request and check the separately traced observations against the panel."""
    bodies = lookup(folder, "receipts", "receipt")
    counters = lookup(folder, "markers", "marker")
    used, touched = set(), set()
    by_case = {}
    for call, assignment in zip(read(folder, "calls"), expected_calls(refs), strict=True):
        require(tuple(call.values())[:7] == assignment, "assignment or order")
        phase, _, api, arm, sweep, _, key = assignment
        body = bodies[call["receipt"]]
        used.add(call["receipt"])
        ref = refs[key]
        require(
            tuple(body.values())[1:] == normalize.response(api, ref),
            "ordered response receipt",
        )
        if phase == "timed":
            require(not call["marker"], "trace in timed sample")
            continue
        marker = counters[call["marker"]]
        touched.add(call["marker"])
        require(panel.expected_action(arm, ref["category"]) == marker["route"], "route")
        patterns = json.loads(ref["markers_" + arm])
        tags = expand(marker)
        require(len(tags) == len(patterns), "trace length")
        require(
            all(re.fullmatch(p, t) for p, t in zip(patterns, tags, strict=True)),
            "counter mismatch",
        )
        require(tuple(marker.values())[1:] == normalize.counters(tags), "counter encoding")
        by_case.setdefault((api, sweep, key), {})[arm] = marker
    require(
        len(by_case) == 48 and used == bodies.keys() and touched == counters.keys(),
        "coverage",
    )
    return [work(api, sweep, key, rows, refs[key]) for (api, sweep, key), rows in by_case.items()]


def work(api, sweep, key, rows, ref):
    require(rows.keys() == set(panel.ARMS), "incomplete arm coverage")
    require(len({r["bridge"] for r in rows.values()}) == 1, "different producer counters")
    _, _, _, uniform, pushes = rows["T"]["group"].split(",")
    result = dict(api=api, sweep=sweep, key=key, rows=ref["rows"], weighted=uniform, pushes=pushes)
    for arm in "FSTXZ":
        route = rows[arm]
        packed = route["packed"].split(",")
        result[arm + "_runs"] = packed[1] if route["packed"] else ""
        result[arm + "_passes"] = packed[5] if route["packed"] else ""
    return result


def report(details, out: Path | None):
    if out:
        with out.open("x", encoding="ascii", newline="") as stream:
            w = csv.DictWriter(stream, list(details[0]), delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(details)
    for arm in "STZX":

        def pair(item, letter):
            return item[letter + "_runs"], item[letter + "_passes"]

        pairs = [(pair(r, arm), pair(r, "F")) for r in details if r[arm + "_runs"]]
        print(
            f"{arm} and F match on runs and passes in {sum(u == v for u, v in pairs)}/{len(pairs)} traced pairs."
        )
    for name, cohort in (("Primary", panel.PRIMARY), ("Secondary", panel.SECONDARY)):
        totals = Counter()
        for r in details:
            if r["api"] == "ids" and r["sweep"] == "0" and r["key"] in cohort:
                totals.update({k: int(r[k]) for k in ("rows", "pushes")})
        print(
            f"{name} panel has {totals['rows']:,} logical rows and {totals['pushes']:,} T pushes per sweep."
        )
