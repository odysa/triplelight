"""Check paper contrasts from archived half medians. Raw answer replay is separate."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from math import isclose
from pathlib import Path
from statistics import geometric_mean
import tarfile

from .role_costs import require


STORE = Path(__file__).resolve().parents[2] / "bench/results/system-mirror-01"
PINS = {
    "registration.json": "b230989a8904031281fb3852eb39f00adb13de59d765fc8c632f44e234771de3",
    "train.tar.gz": "647d34a9fe583a11f03f083e593a33a66552dee841f6cab06f3b63a7147a4ba0",
    "held.tar.gz": "75c18d079de1e17b14daf7091f6289aacb807f438964e1636057b8cdf0f8c71c",
}
MAIN = "main", "default"
CANDIDATE = "compact", "packed-product"
QUERY = "weighted-count"
WARM = {"intersection-count", "intersection-select", "star-count", "path-count",
        "path-select", QUERY, "weighted-select", "inverse-count", "inverse-select"}


def reports(root):
    for key, pin in PINS.items():
        require(sha256((root / key).read_bytes()).hexdigest() == pin, key)
    reg = json.loads((root / "registration.json").read_bytes())
    for folder, split in (("train", "training"), ("held", "held")):
        with tarfile.open(root / (folder + ".tar.gz")) as bundle:
            for code, families in reg[split].items():
                for family in families:
                    case = f"{family}-{code}"
                    row = json.loads(bundle.extractfile(f"{folder}/{case}.json").read())
                    job = row["workload"]
                    require(not row["smoke"] and row["boot"] == reg["boot"]
                            and row["fingerprint"] == reg["inputs"][code]["contract"]["fingerprint"]
                            and (job["split"], job["family"], job["size"]) == (folder, family, int(code)),
                            f"registration mismatch {case}")
                    yield case, row


def coverage(row):
    tally = Counter(diagnostics=len(row["diagnostics"]))
    require(all(x["status"] == "ok" for x in row["diagnostics"]), "incomplete diagnostic")
    for sample in row["samples"]:
        n = sample["assigned"]
        require(sample["statuses"] == {"ok": n} and n > 0, "incomplete request")
        tally[sample["kind"]] += n
    count = sum(tally.values())
    require(row["requests"]["statuses"] == {"ok": count} and row["requests"]["assigned"] == count,
            "requests disagree")
    prime = row["priming"]
    require(prime["statuses"] == {"ok": prime["assigned"]}, "priming mismatch")
    tally["priming"] = prime["assigned"]
    return tally


def ratios(row, mode, cache, arm):
    def medians(target):
        selected = [s for s in row["samples"] if s["kind"] == "latency"
                    and (s["layout"], s["policy"]) == target
                    and (s["mode"], s["cache"]) == (mode, cache)]
        repeats = 6 if row["workload"]["size"] == 257 else 4
        require(all(s["assigned"] == (repeats if cache == "warm" else 2) for s in selected),
                "assignment count")
        values = {s["query"]: s["paired_medians_ns"] for s in selected}
        require(len(selected) == len(values) and all(len(v) == 2 and min(v) > 0 for v in values.values()),
                "incomplete paired medians")
        return values

    reference, test = medians(MAIN), medians(arm)
    require(reference.keys() == (WARM if cache == "warm" else {QUERY}), "query list")
    if arm == CANDIDATE:
        require(reference.keys() == test.keys(), "primary missing")
    ratios = {q: geometric_mean(x / y for x, y in zip(reference[q], test[q], strict=True))
              for q in test}
    value = geometric_mean(ratios.values())
    reported, = (e for e in row["latency"] if (e["layout"], e["policy"]) == arm
                 and (e["cache"], e["mode"]) == (cache, mode))
    require(isclose(value, reported["all_assigned_geomean"], rel_tol=1e-12) and
            reported["assigned_queries"] == reported["comparable_queries"] == len(ratios),
            "different latency denominator")
    return ratios, value


def weighted(row):
    arms = (CANDIDATE, ("compact", "cursor-product"), ("compact", "packed-cells"),
            ("control", "packed-product"), ("compact", "default"))
    result = {}
    for arm in arms:
        values, _ = ratios(row, "http", "warm", arm)
        diag, = (d for d in row["diagnostics"] if (d["layout"], d["policy"]) == arm
                 and d["query"] == QUERY)
        factors = diag["factors"]
        work = factors[0]["scanned"] if factors else None
        result["/".join(arm)] = dict(ratio=values[QUERY], examined=work,
                                     events=diag["traversal"]["events"],
                                     donors=diag["packed"].get("donor_bytes", 0),
                                     rows=diag["reservations"]["materialized_rows"])
    return result


def contrasts(row):
    cells = {}
    for s, a, t in product(range(2), repeat=3):
        layout = "compact" if s else "control"
        policy = ("packed" if a else "cursor") + ("-product" if t else "-cells")
        rates, _ = ratios(row, "http", "warm", (layout, policy))
        cells[s, a, t] = rates[QUERY]
    summary = {}
    for i, axis in enumerate(("storage", "access", "traversal")):
        differences = [v/cells[key[:i]+(0,)+key[i+1:]]
                       for key, v in cells.items() if key[i]]
        summary[axis] = geometric_mean(differences)
    summary["diagonal"] = cells[1, 1, 1]/cells[0, 0, 0]
    return summary


def components(row):
    sizes = {}
    for name in ("main", "compact"):
        attempts = row["builds"][name]
        first, second = attempts
        fields = ("index_bytes", "dictionary_bytes", "store_bytes")
        require(first["status"] == second["status"] == "complete" and
                all(first[k] == second[k] for k in fields) and
                first["index_bytes"] + first["dictionary_bytes"] + 170 == first["store_bytes"],
                "component accounting")
        sizes[name] = {k: first[k] for k in fields}
    recorded = [d for d in row["diagnostics"] if (d["layout"], d["policy"]) == CANDIDATE]
    require(len(recorded) == len(WARM) and {d["query"] for d in recorded} == WARM
            and sum(d["weighted"] for d in recorded) == 2
            and sum(d["traversal"]["events"] > 0 for d in recorded) == 6,
            "different diagnostic dispatch")
    return sizes


def check(root):
    totals, held = Counter(), {}
    seen = set()
    for case, row in reports(root):
        require(case not in seen, "duplicate case")
        seen.add(case)
        totals.update(coverage(row))
        primary = {}
        for mode in ("ids", "owned", "http"):
            for cache in ("warm", "cold-open"):
                values, mean = ratios(row, mode, cache, CANDIDATE)
                primary[mode + "/" + cache] = mean
                if mode == "http" and cache == "warm":
                    primary["queries"] = values
        if row["workload"]["split"] == "held":
            held[case] = dict(primary=primary, weighted=weighted(row),
                              factorial=contrasts(row), components=components(row))
    require(len(seen) == 11 and held.keys() == {"braid-257", "braid-1025"}, "assignment")
    require(totals == dict(latency=27702, throughput=13320, diagnostics=1373, priming=13320),
            "request inventory")
    return {"counts": totals, "held": held}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, nargs="?", default=STORE)
    print(json.dumps(check(parser.parse_args().results), indent=2, sort_keys=True))
