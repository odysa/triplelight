"""Offline checks for the eight embedded Rust startup measurements."""
from pathlib import Path
import argparse
import csv
from hashlib import sha256
import io
import json
import re

ROOT = Path(__file__).resolve().parent
TL, OX = "TripleLight", "Oxigraph"
ORDER = ((1, 1, TL), (1, 2, OX), (2, 1, OX), (2, 2, TL))
HEADER = "pair position engine worker calls open_ms query_ns drop_ns process_ns".split()


def require(test, reason):
    if not test:
        raise ValueError(reason)


def rows_to_csv(rows):
    text = io.StringIO(newline="")
    out = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return text.getvalue().encode("ascii")


def reconcile(records):
    expected = [(*job, role, n) for job in ORDER for role, n in (("probe", 2), ("owned", 120))]
    results = []
    for row, spec in zip(records, expected, strict=True):
        require(list(row) == HEADER, "observation schema")
        require(tuple(row[k] for k in HEADER[:5]) == tuple(map(str, spec)), "assignment sequence")
        require(re.fullmatch(r"(0|[1-9][0-9]*)\.[0-9]{6}", row["open_ms"]), "opening precision")
        opening = int(row["open_ms"].replace(".", ""))
        costs = []
        for k in ("query_ns", "drop_ns", "process_ns"):
            require(re.fullmatch(r"0|[1-9][0-9]*", row[k]), "noncanonical integer")
            costs.append(int(row[k]))
        query, drop, wall = costs
        require(0 < opening <= opening + query + drop <= wall < 2**63, "process bracket")
        results.append(dict(row, open_ns=opening, residual_ns=wall-opening-query-drop,
                            open_fraction=f"{opening / wall:.9f}"))
    return results


def read_csv(path):
    raw = path.read_bytes()
    records = list(csv.DictReader(io.StringIO(raw.decode("ascii"), newline="")))
    require(records and rows_to_csv(records) == raw, "noncanonical CSV")
    return records


def crosscheck(path, rows):
    """Check numerical consistency against a separately verified owned projection."""
    header = json.loads((path/"sessions.json").read_bytes())
    require(header["interface"] == "Owned" and len(header["runs"]) == 4, "wrong interface or run count")
    attempts = read_csv(path/"attempts.csv")
    lifecycle = read_csv(path/"lifecycle.csv")
    require(len(attempts) == 480 and len(lifecycle) == 4, "peer denominator")
    for i, spec in enumerate(ORDER):
        def identity(x):
            return (int(x["pair"]), int(x["position"]), x["engine"]) == spec and x["suite"] == "Explore"
        run, life = header["runs"][i], lifecycle[i]
        require(identity(run) and identity(life) and life["server_or_owner_ok"] == "1", "assignment")
        stages = {s["action"]: s for s in run["stages"]}
        for k, worker in enumerate(("probe", "owned")):
            row = rows[2*i+k]
            stage = stages[worker]
            require(stage["status"] == "ok" and stage["elapsed_ns"] == int(row["process_ns"]),
                    "worker clock")
            if worker == "probe":
                require(len(run["probes"]) == 2 and all(p["status"] == "completed" for p in run["probes"]),
                        "count gate")
                elapsed = sum(p["elapsed_ns"] for p in run["probes"])
                require(elapsed == int(life["gate_elapsed_ns"]), "gate clock")
                wall = int(life["probe_owner_ns"])
            else:
                batch = attempts[120*i:120*(i+1)]
                require(all(identity(t) and t["status"] == "completed" for t in batch), "query assignment")
                elapsed = sum(int(t["elapsed_ns"]) for t in batch)
                require(elapsed == int(life["query_elapsed_ns"]), "query clock")
                require(sum(int(t["drop_ns"]) for t in batch) == int(row["drop_ns"]), "drop clock")
                wall = int(life["owner_process_ns"])
            require(wall == int(row["process_ns"]) and elapsed == int(row["query_ns"]), "interval mismatch")


def check(root, paired=None, pin=None):
    source = root/"observations.csv"
    if pin is not None:
        require(sha256(source.read_bytes()).hexdigest() == pin, "observation digest")
    rows = reconcile(read_csv(source))
    require(rows_to_csv(rows) == (root/"reconciled.csv").read_bytes(), "changed arithmetic")
    if paired is not None:
        crosscheck(paired, rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", type=Path)
    parser.add_argument("--pin")
    args = parser.parse_args()
    rows = check(ROOT, args.paired, args.pin)
    print("Validated four count processes and four owned-result processes.")
    if args.paired:
        print("Paired observations agree on all shared process and query clocks.")
