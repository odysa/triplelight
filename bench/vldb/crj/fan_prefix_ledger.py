"""Capture or validate aggregate ordered fan receipts without disclosing graph IDs."""
from argparse import ArgumentParser, Namespace
from itertools import product
import json
import os
from pathlib import Path
import re
import sys

from ..wdbench.prepare import digest
from .fan_prefix import summarize
from .postings.wdbench import _evidence
from .prefixes.capture import LARGE, MANIFEST, REFERENCE, cohort, reference

RESULTS = REFERENCE.parents[1] / "crj-fan-prefix"
REVISIONS = {
    "rescan1": "6ac5a5d0d63def7e661173ceea36631e683c4466",
    "depot1": "d3d14025b9e3a48dfc3750fb5d9c92a0895784dc",
    "depot2": "6201600b7b5a58b951d4b55dec7f3f69ed868a5d",
}
SHAPE = ("rows", "sources", "targets", "pairs")
WORK = ("events", "edges", "rounds")
FAN = ("fan_centers", "prefix_nodes", "tape_bytes", "prefix_skipped")
RESCAN = ("rescan_default", "rescan_exceptions", "rescan_bytes")
TRIAL = {"status", "memory_mib", "arm", "input_sha256"}
COUNTERS = SHAPE + WORK + ("seeks", "peak_bytes")
ORDERED = "1f8d2fd06fbf8610b449bdf23add49db76662ea13fe4ff9a4f6746a27e7e464e"


def plan(build):
    arms = ("meeting:1", "meeting:fan-prefix", "meeting:fan-exact", "sink4:fan-prefix",
            "sink4:off", "bid4-4:fan-prefix", "solo4:fan-prefix")
    if build == "rescan1":
        controls = (arms[0], "meeting:fan-online", arms[1], "sink4:off", "sink4:fan-prefix")
        rescan = ("meeting:fan-rescan", "meeting:fan-rescan-all", "sink4:fan-rescan",
                  "sink4:fan-rescan-all", "solo4:fan-rescan", "bid4-4:fan-rescan", "cycle-priced4:fan-rescan")
        return (list(product((1024, 128, 96, 64, 48), controls + rescan))
                + list(product((44, 40, 36, 32, 28, 24), rescan)))
    if build == "depot1":
        high = arms + ("meeting:fan-bag", "bid4-4:fan-bag", "cycle-priced4:fan-prefix")
        low = tuple(a for a in arms if a not in ("meeting:fan-exact", "bid4-4:fan-prefix"))
        return [(1024, a) for a in high] + [(128, a) for a in low]
    return list(product((1024, 128, 96, 64), (arms[0], "meeting:fan-online", *arms[1:])))


def forecasts(record):
    """Prior independent predictions keyed by scheduler on exactly this demand order."""
    original = _evidence("expanded")[LARGE, "meeting"]
    if (record["id"] != LARGE or record["totals"]["accepted"] != reference()["answers"][LARGE][0]
            or any(record["totals"][k] != original[k] for k in ("pairs", "rows"))
            or any(record[k] != original[k] for k in ("trace_sha256", "demand_sha256"))):
        raise ValueError("incorrect demand cohort")
    predictions = {"meeting": original}
    for path in ("sink/predictions", "sink/prices", "solo/predictions", "signs/predictions"):
        data = REFERENCE.parents[1] / "crj-posting-oracle" / (path+".jsonl")
        row, = [r for r in map(json.loads, data.read_bytes().splitlines()) if r["id"] == LARGE]
        if row["demand_sha256"] != record["demand_sha256"] or any(row[k] != original[k] for k in SHAPE):
            raise ValueError("wrong scheduling prediction")
        if path == "sink/prices":
            predictions["bid4-4"], = [r for r in row["predictions"]["w4"] if r["alpha"] == 4]
        else:
            predictions.update(row["predictions"])
    return original, predictions


def validate(profile, build, ledger):
    summary = summarize(profile)
    t = profile["totals"]
    original, predicted = forecasts(profile)
    if (set(ledger) != {"id", "manifest", "revision", "worker_sha256", "runs"}
            or ledger["revision"] != REVISIONS[build] or ledger["manifest"] != MANIFEST
            or ledger["id"] != LARGE or not re.fullmatch("[a-f0-9]{64}", ledger["worker_sha256"])):
        raise ValueError("wrong worker metadata")
    successful = partial = 0
    for row, (budget, arm) in zip(ledger["runs"], plan(build), strict=True):
        if ((row["memory_mib"], row["arm"]) != (budget, arm)
                or not re.fullmatch("[a-f0-9]{64}", row["input_sha256"])):
            raise ValueError("wrong trial")
        if row["status"] == "memory_limit":
            if budget == 1024 or not TRIAL <= set(row) <= TRIAL | {"partial"}:
                raise ValueError("unexpected refusal")
            if "partial" in row:
                failed = row["partial"]
                fields = COUNTERS + (("items",) if arm.startswith(("bid", "cycle-priced")) else ())
                if (set(failed) != {"reason", *fields} or failed["reason"] not in ("capacity", "producer")
                        or any(type(failed[k]) is not int or failed[k] < 0 for k in fields)
                        or failed["peak_bytes"] > budget << 20):
                    raise ValueError("unexpected partial dispatch")
                partial += 1
            continue
        if (row["status"] != "ok" or row["ordered_sha256"] != ORDERED
                or row["typed"] != reference()["answers"][LARGE]):
            raise ValueError("answer mismatch")
        successful += 1
        policy, factor = arm.split(":")
        prefix = factor in ("fan-prefix", "fan-online", "fan-bag")
        rescan = factor in ("fan-rescan", "fan-rescan-all")
        counters = COUNTERS + (FAN if prefix or rescan else ())
        if rescan:
            counters += RESCAN[1:]
            if row.get("rescan_default") is not False:
                raise ValueError("unexpected majority verdict")
        expected_fields = TRIAL.union(counters, {"typed", "ordered_sha256"})
        if rescan:
            expected_fields.add("rescan_default")
        if (set(row) != expected_fields
                or any(type(row[k]) is not int for k in counters)):
            raise ValueError("unexpected worker fields")
        p = predicted[policy]
        if (any(row[k] != original[k] for k in SHAPE)
                or any(row[k] != p[k] for k in WORK)
                or row["seeks"] != p.get("items", p["events"])
                or not 0 < row["peak_bytes"] <= budget << 20):
            raise ValueError("reachability work or memory mismatch")
        if rescan:
            share = factor == "fan-rescan"
            expected = (t["centers"], t["nodes"] if share else 0, 0, t["skipped"] if share else 0)
            if (tuple(row[k] for k in FAN) != expected or row["rescan_exceptions"] != 8707
                    or row["rescan_bytes"] != 327680 or row["rescan_bytes"] > row["peak_bytes"]):
                raise ValueError("incorrect second-pass selection")
        if prefix:
            expected = (t["centers"], t["nodes"], 0 if factor == "fan-online" else t["tape"],
                        0 if factor == "fan-bag" else t["skipped"])
            if tuple(row[k] for k in FAN) != expected:
                raise ValueError("fan prediction mismatch")
    return dict(**summary, ok=successful, memory_limit=len(plan(build))-successful, partial=partial)


def capture(binary, build, directory, source, store):
    """One fresh worker for each cell. Keep all dispatches local."""
    paths = sys.path.copy()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    try:
        from run import session, check_body
    finally:
        sys.path[:] = paths

    case, = cohort(source, store, "expanded")
    directory.mkdir(mode=0o700)
    os.environ["RAYON_NUM_THREADS"] = "2"
    for mb, arm in plan(build):
        mode, factor = arm.split(":")
        name = f"{build}-{mode}-{factor}-{mb}"
        log = directory / ("debug-"+name+".jsonl")
        log.touch(exist_ok=False)
        cfg = Namespace(timeout=60, grace=2, startup_timeout=200, store=store, cache_mb=1024,
                        memory_mb=mb, max_bytes=512 << 20, max_rows=1000000, dispatch_path=log,
                        crj=mode, factor=None if factor == "off" else factor,
                        expected_triples=reference()["expected_triples"])
        with session("ids", binary, cfg) as worker:
            sample, body = worker.ask(case.query)
            if body is not None:
                sample.update(check_body(body, case.variables, cfg.max_rows, sample.get("id_rows")))
                sample["ordered_raw"] = digest(body)
            del body
        sample.update(id=LARGE, batches=list(map(json.loads, log.read_bytes().splitlines())))
        with (directory / ("probe-"+name+".jsonl")).open("x") as out:
            print(json.dumps(sample), file=out)


def project(binary, build, directory):
    runs = []
    for mb, arm in plan(build):
        raw = (directory / f"probe-{build}-{arm.replace(':', '-')}-{mb}.jsonl").read_bytes()
        attempt = json.loads(raw)
        if attempt["id"] != LARGE:
            raise ValueError("wrong query")
        row = dict(memory_mib=mb, arm=arm, input_sha256=digest(raw), status=attempt["status"])
        if row["status"] == "ok":
            batch, = attempt["batches"]
            if (batch["strategy"] != arm.split(":")[0] or batch["eligible"] is not True
                    or batch["fallback"] is not False or batch["plus"] is not True
                    or batch["inverse"] is not False or batch["predicate_known"] is not True
                    or batch["counts"] != 0 or attempt["typed"][0] != attempt["id_rows"]):
                raise ValueError("unexpected worker selection")
            row.update(ordered_sha256=attempt["ordered_raw"], typed=attempt["typed"])
            row.update({k: batch[k] for k in COUNTERS})
            row.update({k: batch[k] for k in FAN + RESCAN if k in batch})
        elif "typed" in attempt or "ordered_raw" in attempt or "id_rows" in attempt:
            raise ValueError("refused attempt with output")
        elif attempt["batches"]:
            batch, = attempt["batches"]
            if batch["strategy"] != arm.split(":")[0] or batch["fallback"] is not True:
                raise ValueError("unexpected partial trial")
            row["partial"] = {k: batch[k] for k in COUNTERS + ("reason", "items") if k in batch}
        runs.append(row)
    return dict(id=LARGE, manifest=MANIFEST, revision=REVISIONS[build],
                worker_sha256=digest(binary.read_bytes()), runs=runs)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("build", choices=REVISIONS)
    parser.add_argument("--project", nargs=2, metavar=("BINARY", "PRIVATE"), type=Path)
    parser.add_argument("--capture", nargs=2, metavar=("SOURCE", "STORE"), type=Path)
    args = parser.parse_args()
    if args.capture and not args.project:
        parser.error("--capture also needs --project")
    profile = json.loads((RESULTS/"profile.json").read_bytes())
    if args.project:
        binary, private = args.project
        if args.capture:
            capture(binary, args.build, private, *args.capture)
        result = project(binary, args.build, private)
        validate(profile, args.build, result)
    else:
        saved = json.loads((RESULTS/(args.build+".json")).read_bytes())
        result = validate(profile, args.build, saved)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
