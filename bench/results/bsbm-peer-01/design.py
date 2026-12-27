"""Strict numerical grammar for the paired native comparison. Standard library only."""
from pathlib import Path
import csv
import io
import json
import re

TL, OX = "TripleLight", "Oxigraph"
ROSTER = ((1, 1, TL), (1, 2, OX), (2, 1, OX), (2, 2, TL))
EXPLORE, SHAPE = "Explore", "Shapes"
DATASETS = {
    EXPLORE: (10_102_032, 2_621_082_809),
    SHAPE: (9_207_080, 1_256_488_391),
}
EXPLORE_KEYS = [f"q{x:03d}" for x in (*range(1, 17), 19, 22, 23, 24)]
ROWS = {
    EXPLORE: dict(zip(EXPLORE_KEYS, [3, 16, 13, 1, 20, 22, 2, 16, 19, 5, 3, 10, 5, 3, 8, 4, 6, 1, 3, 10], strict=True)),
    SHAPE: {"Q1": 10, "Q3": 10, "Q4": 10},
}
ORDERED = {EXPLORE: {"q001", "q004", "q007", "q010", "q013", "q016", "q019", "q022", "q023"},
           SHAPE: {"Q1", "Q3", "Q4"}}
GOOD = "completed"
PROCESS = {"ok", "error", "timeout", "oom", "format_error"}
PAIRED = {GOOD, "wrong", "invalid", "count_disagreement"}
OUTCOMES = PAIRED | {"blocked", "unpaired_export", "timeout", "error", "oom", "format_error"}
COLUMNS = "suite pair position engine pass label ordinal status elapsed_ns drop_ns rows response_bytes".split()
ROOT = Path(__file__).resolve().parent


def require(ok, why):
    if not ok:
        raise ValueError(why)


def integer(value, lo=0, hi=(1 << 63) - 1):
    require(type(value) is int and lo <= value <= hi, "integer outside allowed range")
    return value


def fields(obj, keys):
    require(type(obj) is dict and obj.keys() == set(keys.split()), "unexpected object fields")


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")


def equal(a, b, why):
    require(encode(a) == encode(b), why)


def read_bytes(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size < 2 << 20, "unsafe input")
    return path.read_bytes()


def csv_bytes(rows, names=None):
    require(rows or names, "empty table")
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=names or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("ascii")


def read_inputs(root):
    raw = read_bytes(root / "sessions.json")
    sessions = json.loads(raw)
    require(encode(sessions) == raw, "noncanonical sessions")
    wire = read_bytes(root / "attempts.csv")
    reader = csv.DictReader(io.StringIO(wire.decode("ascii")))
    require(reader.fieldnames == COLUMNS, "attempt columns")
    rows = list(reader)
    for row in rows:
        fields(row, " ".join(COLUMNS))
        for key in ("pair", "position", "pass", "ordinal", "elapsed_ns", "drop_ns", "rows", "response_bytes"):
            value = row[key]
            require(value == "" or re.fullmatch(r"(0|[1-9]\d{0,18})", value), "invalid CSV number")
            row[key] = None if value == "" else integer(int(value))
    require(csv_bytes(rows, COLUMNS) == wire, "attempt encoding")
    return sessions, rows


def suite_order(mode):
    require(mode in ("HTTP", "Owned"), "unknown interface")
    return [EXPLORE, SHAPE] if mode == "HTTP" else [EXPLORE]


def roster(mode):
    for suite in suite_order(mode):
        for trial, position, engine in ROSTER:
            yield dict(suite=suite, pair=trial, position=position, engine=engine)


def sequence(suite):
    for turn in range(2):
        for key in ROWS[suite]:
            for repeat in range(3):
                yield turn + 1, key, 3 * turn + repeat


def audit_stage(stage, action):
    fields(stage, "action status return_code elapsed_ns cpu_us peak_rss_bytes samples visible_bytes dot_file_bytes")
    require(stage["action"] == action and stage["status"] in PROCESS, "unexpected lifecycle action")
    rc = integer(stage["return_code"], -255, 255)
    require((stage["status"] in ("ok", "format_error")) == (rc == 0) or stage["status"] == "timeout",
            "process status/exit mismatch")
    integer(stage["elapsed_ns"], 1)
    integer(stage["cpu_us"])
    integer(stage["peak_rss_bytes"], int(stage["status"] == "ok"))
    if action in ("build", "load", "optimize"):
        integer(stage["samples"])
        require(integer(stage["dot_file_bytes"]) <= integer(stage["visible_bytes"]), "sample accounting")
    else:
        require(all(stage[k] is None for k in ("samples", "visible_bytes", "dot_file_bytes")), "spurious samples")


def owned_stream(stage, calls):
    """Each confirmed process line needs a paired export. Keep incomplete suffixes visible."""
    prefix = 0
    while prefix < len(calls) and calls[prefix]["status"] in PAIRED:
        prefix += 1
    if stage["status"] == "ok":
        require(prefix == len(calls), "incomplete successful owner")
    for i, item in enumerate(calls[prefix:]):
        if item["status"] != "unpaired_export":
            expected = stage["status"] if i == 0 else "blocked"
            require(item["status"] == expected, "request after an interrupted owner")


def audit_run(mode, job, run):
    fields(run, "suite pair position engine session_ns ready_ns http_sampled_max_rss_bytes "
                "stages store_bytes image_status probes q3_witness")
    equal({k: run[k] for k in job}, job, "wrong start order")
    integer(run["session_ns"], 1)
    native = job["engine"] == TL
    stages = run["stages"]
    require(type(stages) is list and stages, "expected a lifecycle")
    actions = ["build", "verify"] if native else ["load", "optimize"]
    first = stages[0]
    audit_stage(first, actions[0])
    cursor = 1
    ready = first["status"] == "ok"
    if ready:
        require(len(stages) >= 2, "missing follow-up stage")
        audit_stage(stages[1], actions[1])
        cursor += 1
        ready = stages[1]["status"] == "ok"
    require(run["image_status"] in PROCESS, "bad image status")
    expected = first["status"] if native or cursor == 1 else stages[1]["status"]
    require(run["image_status"] == expected or (not native and expected == "ok" and
            run["image_status"] == "format_error"), "image status inconsistent")
    ready &= run["image_status"] == "ok"
    if run["store_bytes"] is not None:
        integer(run["store_bytes"], int(run["image_status"] == "ok"))
    else:
        require(run["image_status"] != "ok", "missing store charge")
    probes = run["probes"]
    require(type(probes) is list and len(probes) == (1 if mode == "HTTP" else 2), "gate denominator")
    for probe in probes:
        fields(probe, "status elapsed_ns")
        require(probe["status"] in OUTCOMES, "unknown gate result")
        if probe["elapsed_ns"] is not None:
            integer(probe["elapsed_ns"])
        require((probe["status"] in PAIRED) == (probe["elapsed_ns"] is not None), "mismatched gate clock")
    passed = all(x["status"] == GOOD for x in probes)
    if mode == "HTTP":
        require(ready and passed, "unexpected HTTP gate")
        integer(run["ready_ns"], 1)
        integer(run["http_sampled_max_rss_bytes"], 1)
    else:
        require(run["ready_ns"] is None and run["http_sampled_max_rss_bytes"] is None, "cross-interface fields")
        if ready:
            require(len(stages) > cursor, "missing probe owner")
            audit_stage(stages[cursor], "probe")
            owned_stream(stages[cursor], probes)
            require(stages[cursor]["elapsed_ns"] >= sum(x["elapsed_ns"] or 0 for x in probes), "probe clock")
            passed &= stages[cursor]["status"] == "ok"
            cursor += 1
        else:
            require(all(probe["status"] == "blocked" for probe in probes), "gate after build refusal")
        if passed:
            require(len(stages) > cursor, "missing workload owner")
            audit_stage(stages[cursor], "owned")
            cursor += 1
    require(len(stages) == cursor, "extra lifecycle action")
    if mode == "HTTP" and job["suite"] == SHAPE and not native:
        equal(run["q3_witness"], dict(attempts=6, retained_files=1, ordered_keys=10, same_datatype=10,
                                       lexical_differences=10, same_decimal=10, same_binary32=10),
              "Q3 diagnostic census")
    else:
        require(run["q3_witness"] is None, "foreign witness")
    return passed and stages[-1]["status"] == "ok"


def audit_call(mode, job, row, turn, label, ordinal):
    fields(row, " ".join(COLUMNS))
    identity = dict(job, label=label, ordinal=ordinal)
    identity["pass"] = turn
    equal({k: row[k] for k in identity}, identity, "changed request order")
    status = row["status"]
    require(status in OUTCOMES, "unknown outcome")
    if mode == "HTTP":
        mismatch = job["suite"] == SHAPE and job["engine"] == OX and label == "Q3"
        require(status == ("wrong" if mismatch else GOOD), "HTTP outcome drift")
        integer(row["elapsed_ns"], 1)
        integer(row["response_bytes"], 1)
        require(row["drop_ns"] is None, "HTTP has no drop timer")
    else:
        require(row["response_bytes"] is None, "owned has no HTTP drain")
        issued = status in PAIRED
        require(all((row[k] is not None) == issued for k in ("elapsed_ns", "drop_ns", "rows")), "paired export")
        if issued:
            integer(row["elapsed_ns"])
            integer(row["drop_ns"])
    if row["rows"] is not None:
        integer(row["rows"])
    if mode == "HTTP" or status == GOOD:
        equal(row["rows"], ROWS[job["suite"]][label], "reference length")


def validate(header, rows):
    fields(header, "interface runs")
    mode = header["interface"]
    expected = list(roster(mode))
    runs = header["runs"]
    require(type(runs) is list and len(runs) == len(expected), "start count")
    groups = []
    cursor = 0
    for job, run in zip(expected, runs, strict=True):
        eligible = audit_run(mode, job, run)
        batch = []
        for turn, label, ordinal in sequence(job["suite"]):
            require(cursor < len(rows), "short attempt ledger")
            row = rows[cursor]
            audit_call(mode, job, row, turn, label, ordinal)
            batch.append(row)
            cursor += 1
        stage_ns = sum(s["elapsed_ns"] for s in run["stages"])
        query_ns = sum((x["elapsed_ns"] or 0) + (x["drop_ns"] or 0) for x in batch)
        if mode == "HTTP":
            stage_ns += run["ready_ns"] + run["probes"][0]["elapsed_ns"] + query_ns
        elif run["stages"][-1]["action"] == "owned":
            owned_stream(run["stages"][-1], batch)
            require(run["stages"][-1]["elapsed_ns"] >= query_ns, "owned sub-clock overflow")
        else:
            require(all(x["status"] == "blocked" for x in batch), "workload after failed gate")
        require(run["session_ns"] >= stage_ns, "lifecycle exceeds enclosing interval")
        groups.append((run, batch, eligible))
    require(cursor == len(rows) == (552 if mode == "HTTP" else 480), "attempt denominator")
    return groups
