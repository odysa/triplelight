"""Retain the wider first attempt separately from the fixed comparison panel."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import reference
from .capture import capture
from .relay_dispatch import read_ledger
from .slot_dispatch import DIRECTORY, REVISION

STOPPED = ("c2rpqs/429", "c2rpqs/308", "paths/447", "paths/652", "c2rpqs/234", "c2rpqs/273",
           "c2rpqs/304", "c2rpqs/313", "paths/645", "c2rpqs/222", "c2rpqs/129", "c2rpqs/133",
           "c2rpqs/125", "c2rpqs/126", "paths/201", "c2rpqs/6")
EXTRA = ("paths/652", "paths/645", "c2rpqs/222")


def project(binary, path):
    raw = path.read_bytes()
    rows = []
    for r in map(json.loads, raw.splitlines()):
        if r["start"] != 1 or (r.get("typed") and r["typed"][0] != r["id_rows"]):
            raise ValueError("unexpected worker status")
        reasons = [b["reason"] for b in r["batches"]]
        if any(b["strategy"] != "solo4" for b in r["batches"]):
            raise ValueError("wrong policy")
        rows.append(dict(id=r["id"], status=r["status"], typed=r.get("typed"),
                         ordered_raw=r.get("ordered_raw"), dispatch=reasons))
    return dict(revision=REVISION, worker_sha256=digest(binary.read_bytes()),
                input_sha256=digest(raw), attempts=rows)


def references():
    ref = reference()
    jena = json.loads((DIRECTORY.parents[1] / "vldb-wave75/derived.json").read_bytes())
    if (jena["hdt_sha256"] != ref["hdt_sha256"] or jena["mapping_sha256"] != ref["mapping_sha256"]
            or jena["graph"] != ref["graph_variant"]):
        raise ValueError("wrong Jena graph")
    answers = ref["answers"] | {"c2rpqs/429": jena["modes"]["jena"]["outcomes"]["c2rpqs/429"]}
    base = Path(__file__).resolve().parents[1]
    sources = [base.parent / "wdbench/jena/HdtVariant.java",
               *(base / "reference" / f for f in ("ordinal_check.py", "closure_check.py",
                                                   "HdtClosed.java", "HdtSupport.java"))]
    failures = json.loads((DIRECTORY / "extra-refusals.json").read_bytes())
    attempts = failures["attempts"]
    if (failures["sources"] != {f.name: digest(f.read_bytes()) for f in sources}
            or {k: r["status"] for k, r in attempts.items()} != {"paths/652": "frontier_limit", "c2rpqs/222": "iri_guard"}
            or any(not re.fullmatch("[0-9a-f]{64}", r["log_sha256"]) for r in attempts.values())):
        raise ValueError("missing failed reference attempts")
    for key in EXTRA:
        extra = json.loads((DIRECTORY / ("extra-"+key.split("/")[1]+".json")).read_bytes())
        expected = "ordinal-extra-v1"
        files = sources
        if key in attempts:
            expected = "ordinal-arq-v1"
            files = [f for f in sources if f.name != "HdtClosed.java"] + [base / "reference/ordinal_arq.py"]
            if extra["status"] != "ok":
                raise ValueError("failed ARQ answer")
        if (set(extra["answers"]) != {key} or set(extra["query_sha256"]) != {key}
                or extra["suite"] != expected
                or extra["sources"] != {f.name: digest(f.read_bytes()) for f in files}
                or any(extra[k] != ref[k] for k in ("source_commit", "source_sha256", "graph_variant",
                                                     "hdt_sha256", "index_sha256", "mapping_sha256",
                                                     "expected_triples", "expected_subjects", "artifacts_sha256"))):
            raise ValueError("unexpected supplemental identity")
        answers.update(extra["answers"])
    return answers


def verify(record, path=DIRECTORY / "runs.jsonl"):
    panel = read_ledger(path)
    selected = json.loads((DIRECTORY.parents[1] / "crj-reference/static.json").read_bytes())["selection"]
    if tuple(selected)[:len(STOPPED)] != STOPPED:
        raise ValueError("stopped attempts must be the original cohort prefix")
    control = {row["id"]: row["ordered_raw"] for row in panel["runs"] if row["policy"] == "solo4"}
    if (set(record) != {"revision", "worker_sha256", "input_sha256", "attempts"}
            or record["revision"] != REVISION or record["worker_sha256"] != panel["worker_sha256"]
            or not re.fullmatch("[a-f0-9]{64}", record["input_sha256"])):
        raise ValueError("unexpected pilot identity")
    answers = references()
    totals = Counter()
    for row, key in zip(record["attempts"], STOPPED, strict=True):
        if (set(row) != {"id", "status", "typed", "ordered_raw", "dispatch"} or row["id"] != key
                or any(r not in ("eligible", "fixed", "same", "unbound") for r in row["dispatch"])):
            raise ValueError("unexpected pilot row")
        if row["status"] == "ok":
            if (row["typed"] != answers[key] or type(row["typed"][0]) is not int
                    or not re.fullmatch("[a-f0-9]{64}", row["ordered_raw"])
                    or key in control and control[key] != row["ordered_raw"]):
                raise ValueError("pilot answer changed")
        elif row["status"] != "memory_limit" or row["typed"] is not None or row["ordered_raw"] is not None:
            raise ValueError("unexpected pilot failure")
        totals[row["status"]] += 1
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    private = commands.add_parser("capture")
    for key in ("source", "store", "binary", "private"):
        private.add_argument(key, type=Path)
    pack = commands.add_parser("project")
    pack.add_argument("binary", type=Path)
    pack.add_argument("attempts", type=Path)
    pack.add_argument("--panel", type=Path, default=DIRECTORY / "runs.jsonl")
    commands.add_parser("report")
    args = parser.parse_args()
    if args.action == "capture":
        os.umask(0o077)
        os.environ["RAYON_NUM_THREADS"] = "2"
        capture(args, ["solo4"], ordered=True, selected=STOPPED)
    elif args.action == "project":
        data = project(args.binary, args.attempts)
        verify(data, args.panel)
        print(json.dumps(data, sort_keys=True, indent=2))
    else:
        print(json.dumps(verify(json.loads((DIRECTORY / "stopped.json").read_bytes())), sort_keys=True))


if __name__ == "__main__":
    main()
