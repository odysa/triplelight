"""Replay two coverage marginals and a paired verification table. Requires Python 3.12."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SOURCES = {
    "outcomes.tsv": "f5ded80888ed84a998cf7268ce09aacbfde07b4161946813369d9b51722f4404",
    "paired.tsv": "97c6bac0d8dc9788ae682d537edd2d694a19a625ac9d13b4d53202a2928f83d2",
}
GUARD_SUMMARY = "97cff0cf895cae0b409bcf8d5864eb337b1dda6f17d4537b0ddb18a2d5d2b481"
APIS = ("ids", "http")
SCHEDULE = {"gate_assigned": 30, "diagnostic_assigned": 82, "full_assigned": 2658}
FULL = SCHEDULE["full_assigned"]
REFERENCES, ELIGIBLE = 1249, 1247
OUTCOMES = ("match", "unverified", "memory_limit", "output_limit", "timeout",
            "unsupported_bnode", "mismatch", "error", "oom")
PAIRS = ("both", "N_only", "G_only", "neither")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(path, pin):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 65536, "input path")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == pin, "input digest")
    return data


def table(data, keys, measures, sequence):
    """Enforce an exact, ordered roster. No cells of size one or two are accepted."""
    header = "\t".join((*keys, *measures))
    require(data.endswith(b"\n"), "unfinished table")
    columns, *rows = data[:-1].decode("ascii").split("\n")
    require(header == columns and len(rows) == len(sequence), "schema or count")
    result = {}
    for row, key in zip(rows, sequence, strict=True):
        cols = row.split("\t")
        values = cols[len(key):]
        require(tuple(cols[:len(key)]) == key and len(values) == len(measures), "schedule or width")
        require(all(re.fullmatch("0|[1-9][0-9]{0,3}", s) for s in values), "integer encoding")
        cells = dict(zip(measures, map(int, values), strict=True))
        require(all(n == 0 or 3 <= n <= FULL for n in cells.values()), "cell size")
        result[key] = cells
    return result


def overlap(first, second, population=ELIGIBLE):
    """Inclusive possible intersection from two set sizes alone."""
    require(0 <= first <= population and 0 <= second <= population, "gain set size")
    return [max(0, first + second - population), min(first, second)]


def compute(files):
    require(set(files) == set(SOURCES), "release inputs")
    units = [(api, arm) for api in APIS for arm in ("N", "G")]
    counts = table(files["outcomes.tsv"], ("api", "arm"), (*SCHEDULE, *OUTCOMES), units)
    pairs = table(files["paired.tsv"], ("api",), PAIRS, [(api,) for api in APIS])
    assigned = dict.fromkeys(SCHEDULE, 0)
    full = {}
    for api in APIS:
        p = pairs[(api,)]
        require(sum(p.values()) == FULL, "pair census")
        require(FULL - p["neither"] <= ELIGIBLE, "union exceeds eligible roster")
        arms = {}
        for arm in ("N", "G"):
            row = counts[api, arm]
            for key, n in SCHEDULE.items():
                require(row[key] == n, "panel size")
                assigned[key] += n
            require(sum(row[k] for k in OUTCOMES) == FULL, "status census")
            require(row["match"] == p["both"] + p[arm + "_only"], "verification marginal")
            require(row["unverified"] <= FULL - REFERENCES, "unverified with primary")
            require(row["mismatch"] == row["error"] == row["oom"] == 0, "adverse event")
            completed = row["match"] + row["unverified"]
            arms[arm] = dict(completed=completed, incomplete=FULL - completed,
                             **{k: row[k] for k in OUTCOMES})
        full[api] = dict(arms=arms, verified_by_both=p["both"], gains=p["G_only"],
                         losses=p["N_only"], verified_by_neither=p["neither"])
    require(sum(assigned.values()) == 11080, "study census")
    return dict(assignments=assigned, total=sum(assigned.values()), per_interface=full,
                possible_gain_overlap_across_interfaces=overlap(*(full[a]["gains"] for a in APIS)))


def compare(report, guard):
    """Compare aggregate sizes against the frozen guard summary. Never match by row index."""
    earlier = json.loads(checked(guard / "summary.json", GUARD_SUMMARY))
    p = earlier["panels"]["full"]
    require((p["positions"], p["eligible"], p["references"]) == (FULL, ELIGIBLE, REFERENCES),
            "earlier roster")
    checks = {}
    for api in APIS:
        old = p[api]
        new = report["per_interface"][api]
        require((old["gains"], old["losses"]) == (new["gains"], new["losses"]), "gain counts")
        for a, b in (("N", "N"), ("V", "G")):
            grades = old[a]["grades"]
            require(all(v == new["arms"][b][k] for k, v in grades.items()), "coverage grades")
        difference = {k: new["arms"]["G"][k] - old["V"]["statuses"][k]
                      for k in ("timeout", "memory_limit")}
        checks[api] = overlap(old["gains"], new["gains"]), difference
    return checks


def encoded(report):
    return (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guard", type=Path, help="optional earlier wdbench-guard-coverage-01 directory")
    parser.add_argument("--emit", action="store_true", help="emit recomputed JSON without reading summary.json")
    args = parser.parse_args()
    report = compute({k: checked(HERE / k, pin) for k, pin in SOURCES.items()})
    historical = compare(report, args.guard) if args.guard else None
    if args.emit:
        sys.stdout.buffer.write(encoded(report))
        return
    require(encoded(report) == (HERE / "summary.json").read_bytes(), "summary disagreement")
    print("Reconciled", report["total"], "assignments.")
    for api, result in report["per_interface"].items():
        print(api, result["gains"], "gains,", result["losses"], "losses.")
        if historical:
            bounds, difference = historical[api]
            print("Possible overlap with earlier gains from counts alone", bounds)
            print("G minus the earlier guard", difference)


if __name__ == "__main__":
    main()
