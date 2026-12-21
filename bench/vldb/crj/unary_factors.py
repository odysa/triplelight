"""Paired local coverage check of the opt-in unary path factor. No timings."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from ..wdbench.budget_report import records, validate
from ..wdbench.prepare import cases, digest, manifest
from .bound_selection import COLUMNS, CONTROLS, oracle, require

SHORT, MIXED = "c2rpqs/464", "c2rpqs/526"
HDT_REF = "7a6215509cbb3887de9265daed57f51f6e8404694b7792f1efa1f03ee6a5099d"
HDT_HASHES = {
    SHORT: "4b26b6c6319824a020a1bbd24add1dc2f554d83a505abcdd4c6731d9f0c8cb5b",
    MIXED: "4d621938644c901afca6e59d125c5d498f4ca4630f807a75c32012475b5a394f",
}
HDT_ANSWERS = {
    SHORT: [15953, "500d7f62855c2de333089dcaac9812f4e2fb20c02f78822033e6b6ceae5e8232"],
    MIXED: [1193507, "4f6ddaada159b5771cd863a228430a31e74db870ae91978a55e2b9a3459ac12c"],
}
HISTORY = Path(__file__).resolve().parents[2] / "results/vldb-bound-selection/guarded.jsonl"
LIMITS = {"standard": [100_000, 32 << 20], "wide": [2_000_000, 256 << 20]}


# Fixed after the first compact mirror, before opening either tight cell.
PREDICTED_PEAK = (1 << 21)*16 + 8192*16 + 1193507*40


def schedule(compact=False, boundary=False):
    if boundary:
        require(not compact, "boundary check is a separate panel")
        high = (PREDICTED_PEAK + (1 << 20) - 1) >> 20
        for i, cap in enumerate((high, high-1, high-1, high)):
            yield dict(case=MIXED, budget_mib=cap, limits="wide", mirror=i//2, arm="compact")
        return
    panels = ((MIXED, [1024, 96], "wide"),) if compact else (
        (SHORT, [1024], "standard"),
        (MIXED, [1024], "standard"),
        (MIXED, [1024], "wide"),
        ("c2rpqs/272", [1024, 16, 4], "standard"),
        ("paths/213", [1024, 1], "standard"),
        ("paths/510", [1024], "standard"),
    )
    for key, caps, limits in panels:
        if compact:
            arms = ("both", "compact")
        else:
            arms = ("unset", "point", "both") if key == SHORT else ("unset", "both")
        for cap in caps:
            for mirror, order in enumerate((arms, reversed(arms))):
                for arm in order:
                    yield dict(case=key, budget_mib=cap, limits=limits, mirror=mirror, arm=arm)


def panel():
    answers, prior = oracle()
    typed = {key: answers[key] for key in CONTROLS} | HDT_ANSWERS
    hashes = {key: prior["queries"][key] for key in CONTROLS} | HDT_HASHES
    meta = {k: prior[k] for k in ("expected_triples", "full_manifest", "manifest", "jena_reference",
                                  "memory_fields", "cache_mib", "rayon", "timeout", "supervisor")}
    meta.update(version=1, queries=hashes, limits=LIMITS, crj_select="bound", answers=typed,
                ordered_controls=digest(HISTORY.read_bytes()), blank_check="one-cell-b0", hdt_answers=HDT_REF)
    return meta


def earlier():
    path = HISTORY.with_name("unary.jsonl")
    checksum = digest(path.read_bytes())
    require(checksum == "61c5267b07b09cc1e50efbd19a08ad528229933e0e84f5996b8acb5b58625b9d",
            "wrong previous panel")
    return path, checksum


def select_queries(source, meta):
    pool = cases(source, "full")
    full = digest((json.dumps(manifest(pool, "full"), indent=2) + "\n").encode())
    selected = {case.key: case for case in pool if case.key in meta["queries"]}
    require(full == meta["full_manifest"] and
            {k: digest(c.query) for k, c in selected.items()} == meta["queries"], "query bytes changed")
    return selected


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def wide_bag(body, columns, count):
    """Match run_queries.canonical after renaming the sole blank node.

    Decode one binding at a time from the worker's compact wire format.
    The sort stores canonical row strings, not a second parsed DOM.
    """
    text = body.decode()
    start = text.index('"bindings":[') + len('"bindings":[')
    header = json.loads(text[:start] + "]}}", object_pairs_hook=unique)
    require(set(header) == {"head", "results"} and header["results"] == {"bindings": []}
            and sorted(header["head"]["vars"]) == sorted(columns), "invalid projection")
    names = sorted(columns)
    decoder = json.JSONDecoder(object_pairs_hook=unique)
    rows, blanks = [], 0
    pos = start
    for i in range(count):
        if i:
            require(text[pos:pos+1] == ",", "invalid binding separator")
            pos += 1
        row, pos = decoder.raw_decode(text, pos)
        require(isinstance(row, dict) and row.keys() == columns, "incomplete binding")
        for cell in row.values():
            require(isinstance(cell, dict) and isinstance(cell.get("value"), str), "invalid value")
            extra = cell.keys() - {"type", "value"}
            if cell["type"] == "bnode":
                require(not extra and cell["value"] and blanks == 0, "blank scope differs")
                cell["value"] = "b0"
                blanks += 1
            elif cell["type"] == "uri":
                require(not extra, "invalid IRI metadata")
            else:
                require(cell["type"] == "literal" and extra in (set(), {"datatype"}, {"xml:lang"})
                        and all(isinstance(cell[k], str) and cell[k] for k in extra), "invalid literal")
        rows.append(json.dumps([row[k] for k in names], sort_keys=True, separators=(",", ":")).encode())
    require(text[pos:] == "]}}" and blanks == 1, "wrong result length or blank count")
    del text
    rows.sort()
    result = hashlib.sha256(json.dumps(names).encode())
    for row in rows:
        result.update(b"\n")
        result.update(row)
    return dict(status="ok", typed=[len(rows), result.hexdigest()], blank_cells=blanks)


def read_reply(out, case, triples, limits):
    from run import check_body
    from worker import PIPE_STATUSES

    maximum, bytes_cap = LIMITS[limits]
    require(out.readline(80) == f"ready {triples}\n".encode(), "wrong snapshot cardinality")
    status, ns, rows, size = out.readline(128).decode("ascii").split()
    count, size = int(rows), int(size)
    require(status in PIPE_STATUSES and min(count, size, int(ns)) >= 0 and size <= bytes_cap
            and (status == "ok") == bool(size), "invalid frame")
    body = out.read(size)
    require(len(body) == size and not out.read(), "truncated or extra frame")
    if not size:
        if status in ("oversized_rows", "oversized_bytes"):
            require((status == "oversized_rows") == (count > maximum), "invalid output limit")
            return dict(status=status, observed_rows=count)
        return dict(status=status)
    require(count <= maximum, "worker exceeded result limit")
    if limits == "wide":
        result = wide_bag(body, case.variables, count)
    else:
        result = check_body(body, case.variables, maximum, count)
    if result["status"] == "ok":
        result["ordered"] = digest(body)
    return result


def check_hdt(path):
    raw = path.read_bytes()
    require(digest(raw) == HDT_REF, "HDT references changed")
    data = json.loads(raw, object_pairs_hook=unique)
    count, typed = HDT_ANSWERS[MIXED]
    require(data[SHORT] == HDT_ANSWERS[SHORT] and
            data[MIXED] == dict(rows=count, normalized_bag_sha256=typed, blank_cells=1, blank_nodes=1),
            "reference projection changed")


def check_trace(trace):
    require(isinstance(trace, list) and len(trace) <= 1, "unexpected factor diagnostics")
    for entry in trace:
        kind = entry["strategy"]
        fields, flags = {"v", "rows"}, set()
        if kind == "path-factor-decline":
            require(entry["rows"] == 0, "partial output on refusal")
        elif kind == "path-factor":
            fields |= {"branches", "survivors"}
            if "preimage" in entry:
                fields |= {"preimage", "source_keys", "side"}
                flags.add("side_first")
                require(type(entry["side_first"]) is bool and
                        entry["source_keys"] <= entry["preimage"] <= 1 << 17 and
                        entry["survivors"] * entry["side"] <= entry["rows"] <= 1 << 18,
                        "inconsistent inverse access")
            else:
                fields |= {"support", "support_probes", "slots", "calls", "hits", "terminal_tests"}
                if "exception_keys" in entry:
                    fields.add("exception_keys")
                    require(entry["exception_keys"] <= min(1 << 17, entry["calls"]), "too many exceptions")
                elif "exception_refused" in entry:
                    flags.add("exception_refused")
                    require(entry["exception_refused"] is True, "invalid refusal")
                require(entry["hits"] <= entry["calls"] and entry["survivors"] <= entry["rows"]
                        and entry["support"] <= 1 << 17 and entry["slots"] <= 2048
                        and entry["support_probes"] <= 1 << 20, "inconsistent point evaluation")
        else:
            raise ValueError("unknown operator")
        require(set(entry) == fields | {"strategy"} | flags
                and all(type(entry[k]) is int and 0 <= entry[k] < 1 << 64 for k in fields)
                and entry["v"] == 1 and entry.get("branches", 0) <= 8, "malformed operator trace")


def attempt(store, binary, case, folder, trial, meta):
    from worker import worker_env

    folder.mkdir(mode=0o700)
    budget, path = folder / "budget", folder / "factor"
    budget.touch(exist_ok=False)
    path.touch(exist_ok=False)
    cap = trial["budget_mib"]
    env = worker_env(argparse.Namespace(memory_log=budget, crj_select="bound"))
    env.update(RAYON_NUM_THREADS=str(meta["rayon"]), TL_FACTOR_PATH_LOG=str(path))
    if trial["arm"] != "unset":
        env["TL_FACTOR_PATH"] = trial["arm"]
    cmd = [binary, store, str(meta["cache_mib"]), str(meta["timeout"]), str(cap),
           *map(str, LIMITS[trial["limits"]])]
    row = dict(status="worker_error", exit=None, ledger=None, trace=None, **trial)
    with tempfile.TemporaryDirectory(dir=folder) as scratch, tempfile.TemporaryFile(dir=folder) as out:
        env["TRIPLELIGHT_SCRATCH_DIR"] = scratch
        with (folder / "stderr").open("xb") as err:
            try:
                proc = subprocess.run(cmd, env=env, input=case.query + b"\n", stdout=out,
                                      stderr=err, timeout=meta["supervisor"])
                row["exit"] = proc.returncode
                if proc.returncode == 0:
                    out.seek(0)
                    row.update(read_reply(out, case, meta["expected_triples"], trial["limits"]))
            except subprocess.TimeoutExpired:
                row["status"] = "supervisor_timeout"
            except (KeyError, TypeError, ValueError, RecursionError):
                row["status"] = "protocol_error"
        row["leftovers"] = len(list(Path(scratch).iterdir()))
    try:
        record, = records(budget, 1, cap)
        row["ledger"] = [record[k] for k in COLUMNS]
        trace = [json.loads(line, object_pairs_hook=unique) for line in path.read_bytes().splitlines()]
        for event in trace:
            event.pop("elapsed_ns")
        check_trace(trace)
        row["trace"] = trace
    except (ValueError, TypeError, KeyError):
        pass
    return row


def capture(args):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    require(not any(k.startswith(("TL_", "TRIPLELIGHT_")) for k in os.environ), "inherited controls")
    os.umask(0o077)
    meta = panel()
    if args.compact or args.boundary:
        meta["prior_panel"] = earlier()[1]
    if args.boundary:
        meta["predicted_peak"] = PREDICTED_PEAK
    check_hdt(args.hdt_answers)
    selected = select_queries(args.source, meta)
    require(digest((args.store / "MANIFEST").read_bytes()) == meta["manifest"], "wrong graph")
    require(re.fullmatch("[0-9a-f]{40}", args.revision), "invalid source revision")
    meta.update(revision=args.revision, worker=digest(args.binary.read_bytes()))
    args.private.mkdir(mode=0o700)
    with (args.private / "runs.jsonl").open("x") as sink:
        def save(data):
            print(json.dumps(data, sort_keys=True, separators=(",", ":")), file=sink, flush=True)

        save(meta)
        for n, trial in enumerate(schedule(args.compact, args.boundary), 1):
            if args.stop_before and time.time() >= args.stop_before:
                print("end of assigned window", file=sys.stderr)
                break
            case = selected[trial["case"]]
            row = attempt(args.store, args.binary, case, args.private / str(n), trial, meta)
            save(row)
            print(n, case.key, trial["limits"], trial["arm"], trial["budget_mib"], row["status"],
                  row.get("typed") == meta["answers"][case.key], file=sys.stderr, flush=True)


def physical_order():
    historical = {}
    for line in HISTORY.read_bytes().splitlines()[1:]:
        row = json.loads(line)
        key = row["case"]
        if key in CONTROLS and row["status"] == "ok":
            require(historical.setdefault(key, row["ordered"]) == row["ordered"], "historical order")
    require(set(historical) == set(CONTROLS), "missing physical order controls")
    return historical


def verify(path):
    meta, *rows = [json.loads(line, object_pairs_hook=unique) for line in path.read_bytes().splitlines()]
    compact = "prior_panel" in meta
    boundary = "predicted_peak" in meta
    if boundary:
        require(compact and meta.pop("predicted_peak") == PREDICTED_PEAK, "different boundary")
    if compact:
        previous, checksum = earlier()
        require(meta.pop("prior_panel") == checksum, "wrong prior panel")
    require(re.fullmatch("[0-9a-f]{40}", meta.pop("revision"))
            and re.fullmatch("[0-9a-f]{64}", meta.pop("worker")) and meta == panel(), "wrong panel")
    order = physical_order()
    if compact:
        order[MIXED], = {r["ordered"] for r in verify(previous)
                         if r["case"] == MIXED and r["status"] == "ok"}
    expected = list(schedule(compact and not boundary, boundary))
    require(len(rows) == len(expected), "incomplete schedule")
    for trial, row in zip(expected, rows):
        require(all(row[k] == v and type(row[k]) is type(v) for k, v in trial.items()), "wrong cell order")
        fields = set(trial) | {"status", "exit", "ledger", "trace", "leftovers"}
        require(row["exit"] == row["leftovers"] == 0 and type(row["ledger"]) is list
                and len(row["ledger"]) == len(COLUMNS), "worker failure or missing budget")
        validate(dict(zip(COLUMNS, row["ledger"])), 1, row["budget_mib"])
        trace = row["trace"]
        check_trace(trace)
        require(row["arm"] != "unset" or not trace, "unrequested factor")
        require(row["arm"] != "point" or not trace or "preimage" not in trace[0], "unrequested reverse")
        if trace and row["arm"] != "compact":
            require(not ({"exception_keys", "exception_refused"} & trace[0].keys()), "unrequested replay")
        key, status = row["case"], row["status"]
        require(status in ("ok", "oversized_rows", "oversized_bytes", "timeout", "memory_limit"),
                "unscored worker error")
        cap = LIMITS[row["limits"]][0]
        if status == "ok":
            fields |= {"typed", "ordered"}
            require(row["typed"] == meta["answers"][key] and row["typed"][0] <= cap, "typed mismatch")
            require(re.fullmatch("[0-9a-f]{64}", row["ordered"])
                    and order.setdefault(key, row["ordered"]) == row["ordered"], "row order changed")
            if key == MIXED:
                fields.add("blank_cells")
                require(row["blank_cells"] == 1, "wrong blank count")
        elif status.startswith("oversized"):
            fields.add("observed_rows")
            require((row["observed_rows"] > cap) == (status == "oversized_rows")
                    and row["observed_rows"] == meta["answers"][key][0], "capped count mismatch")
        if trace and trace[0]["strategy"] == "path-factor" and status not in ("timeout", "memory_limit"):
            require(trace[0]["rows"] == meta["answers"][key][0], "materialized row count")
        require(set(row) == fields, "unexpected fields")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("capture")
    for key in ("source", "store", "binary", "hdt_answers", "private"):
        run.add_argument(key, type=Path)
    run.add_argument("--revision", required=True)
    run.add_argument("--stop-before", type=int)
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--compact", action="store_true", help="separate bounded replay follow-up")
    mode.add_argument("--boundary", action="store_true", help="check adjacent MiB caps on compact replay")
    check = sub.add_parser("verify")
    check.add_argument("receipt", type=Path)
    check.add_argument("--hdt-answers", type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
        return
    if args.hdt_answers:
        check_hdt(args.hdt_answers)
    rows = verify(args.receipt)
    print(len(rows), "attempts", dict(collections.Counter(r["status"] for r in rows)))


if __name__ == "__main__":
    main()
